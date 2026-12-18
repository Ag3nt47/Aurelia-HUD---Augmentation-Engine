using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

internal sealed class ConsiliumProviderSession : IDisposable
{
    private const int MaxFrameBytes = 64 * 1024;
    private static readonly TimeSpan ReplyTimeout = TimeSpan.FromSeconds(10);

    private Process? provider;
    private int exchangeInProgress;

    public string ProviderInstanceId { get; }

    private ConsiliumProviderSession(Process provider, string providerInstanceId)
    {
        this.provider = provider;
        ProviderInstanceId = providerInstanceId;
    }

    public static async Task<ConsiliumProviderSession> StartAsync(
        string path, string expectedSha256, CancellationToken stop)
    {
        if (!Path.IsPathFullyQualified(path) ||
            !string.Equals(Path.GetExtension(path), ".exe", StringComparison.OrdinalIgnoreCase))
        {
            throw new ArgumentException("Consilium requires an absolute executable path.", nameof(path));
        }

        if (expectedSha256.Length != 64)
            throw new ArgumentException("Consilium requires an executable SHA-256.", nameof(expectedSha256));

        byte[] expected = Convert.FromHexString(expectedSha256);
        stop.ThrowIfCancellationRequested();

        // Keep the verified file open through process creation to deny writes and deletion.
        path = Path.GetFullPath(path);
        using var executable = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        byte[] actual = await SHA256.HashDataAsync(executable, stop).ConfigureAwait(false);
        if (!CryptographicOperations.FixedTimeEquals(actual, expected))
            throw new InvalidDataException("The Consilium executable does not match its expected SHA-256.");

        stop.ThrowIfCancellationRequested();
        var start = new ProcessStartInfo(path)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = Environment.SystemDirectory,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            StandardInputEncoding = new UTF8Encoding(false, true)
        };
        start.ArgumentList.Add("--aurelia-provider-stdio");

        Process child = Process.Start(start)
            ?? throw new IOException("Could not start the Consilium provider.");
        try
        {
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
            using var abort = deadline.Token.Register(static state => CloseProcess((Process)state!), child);
            deadline.CancelAfter(ReplyTimeout);

            var hello = await ReadReplyAsync(child.StandardOutput.BaseStream, deadline.Token).ConfigureAwait(false);
            deadline.Token.ThrowIfCancellationRequested();
            if (hello is not { } message ||
                !message.TryGetProperty("wire_version", out var version) ||
                version.ValueKind != JsonValueKind.String || version.GetString() != "1.0" ||
                !message.TryGetProperty("provider_instance_id", out var identity) ||
                identity.ValueKind != JsonValueKind.String || identity.GetString() is not { } instanceId ||
                !Guid.TryParseExact(instanceId, "D", out var instance) || instance.Version != 4 ||
                instanceId != instance.ToString("D") || message.EnumerateObject().Count() != 2)
            {
                throw new InvalidDataException("Consilium returned an invalid provider session handshake.");
            }
            return new ConsiliumProviderSession(child, instanceId);
        }
        catch
        {
            CloseProcess(child);
            child.Dispose();
            stop.ThrowIfCancellationRequested();
            throw;
        }
    }

    public async Task<JsonElement?> ExchangeAsync(JsonElement approvedExchange, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        byte[] payload = JsonSerializer.SerializeToUtf8Bytes(approvedExchange);
        if (payload.Length >= MaxFrameBytes)
            throw new InvalidDataException("The approved appointment exchange is too large.");

        byte[] frame = new byte[payload.Length + 1];
        payload.CopyTo(frame, 0);
        frame[^1] = (byte)'\n';

        if (Interlocked.CompareExchange(ref exchangeInProgress, 1, 0) != 0)
            throw new InvalidOperationException("An appointment exchange is already in progress.");

        try
        {
            Process child = Volatile.Read(ref provider)
                ?? throw new ObjectDisposedException(nameof(ConsiliumProviderSession));
            stop.ThrowIfCancellationRequested();

            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
            using var abort = deadline.Token.Register(
                static state => ((ConsiliumProviderSession)state!).Dispose(), this);
            deadline.CancelAfter(ReplyTimeout);

            try
            {
                Stream input = child.StandardInput.BaseStream;
                Stream output = child.StandardOutput.BaseStream;
                await input.WriteAsync(frame.AsMemory(), deadline.Token).ConfigureAwait(false);
                await input.FlushAsync(deadline.Token).ConfigureAwait(false);
                JsonElement? reply = await ReadReplyAsync(output, deadline.Token).ConfigureAwait(false);
                deadline.Token.ThrowIfCancellationRequested();
                return reply;
            }
            catch (Exception error) when (stop.IsCancellationRequested)
            {
                throw new OperationCanceledException("Appointment sharing was canceled.", error, stop);
            }
            catch (Exception error) when (deadline.IsCancellationRequested)
            {
                throw new TimeoutException("The Consilium provider did not reply in time.", error);
            }
            catch
            {
                Dispose();
                throw;
            }
        }
        finally
        {
            Volatile.Write(ref exchangeInProgress, 0);
        }
    }

    private static async Task<JsonElement?> ReadReplyAsync(Stream output, CancellationToken stop)
    {
        var frame = new byte[MaxFrameBytes];
        int length = 0;
        while (length < frame.Length)
        {
            int count = await output.ReadAsync(frame.AsMemory(length), stop).ConfigureAwait(false);
            if (count == 0)
                throw new EndOfStreamException("The Consilium provider closed before completing its reply.");

            int newline = Array.IndexOf(frame, (byte)'\n', length, count);
            length += count;
            if (newline < 0) continue;
            if (newline != length - 1)
                throw new InvalidDataException("The Consilium provider returned unexpected data after its reply.");

            using var json = JsonDocument.Parse(frame.AsMemory(0, newline),
                new JsonDocumentOptions { MaxDepth = 32 });
            return json.RootElement.ValueKind switch
            {
                JsonValueKind.Object => json.RootElement.Clone(),
                JsonValueKind.Null => null,
                _ => throw new InvalidDataException("The Consilium provider returned an invalid reply.")
            };
        }

        throw new InvalidDataException("The Consilium provider reply exceeded its size limit.");
    }

    public void Dispose()
    {
        using Process? child = Interlocked.Exchange(ref provider, null);
        if (child is null) return;
        CloseProcess(child);
    }

    private static void CloseProcess(Process child)
    {
        try { child.Kill(); }
        catch (InvalidOperationException) { }
        catch (Win32Exception) { }

        try { child.StandardInput.BaseStream.Dispose(); }
        catch (IOException) { }
        child.StandardOutput.BaseStream.Dispose();
    }
}
