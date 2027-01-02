using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal static class AppointmentShareFlow
{
    internal enum Status
    {
        Complete, NoAppointment, ApprovalDenied, StaleContext, ProviderOffline,
        TransportOffline, DeadlineExceeded, InvalidResult
    }

    internal sealed record Shared(NotepadAppointment.ShareCandidate Candidate, AppointmentShareWire.Cards Cards);

    public static async Task<(Status Status, Shared? Result)> ShareAsync(
        NotepadAppointment source, string executable, string sha256, CancellationToken stop)
    {
        var candidate = await ReadCandidateAsync(source, stop);
        if (candidate is null) return (Status.NoAppointment, null);
        var capturedAt = DateTimeOffset.UtcNow;
        if (!await IsCurrentAsync(source, candidate, stop)) return (Status.StaleContext, null);

        var requestedAt = DateTimeOffset.UtcNow;
        var expiresAt = requestedAt + AppointmentShareWire.RequestLifetime;
        if (!Confirm(candidate.Content, expiresAt, stop))
        {
            stop.ThrowIfCancellationRequested();
            return (DateTimeOffset.UtcNow >= expiresAt ? Status.DeadlineExceeded : Status.ApprovalDenied, null);
        }

        var decidedAt = DateTimeOffset.UtcNow;
        // Let Windows restore the foreground editor after the consent dialog closes.
        var focusWait = Stopwatch.StartNew();
        while (!source.IsForeground() && focusWait.Elapsed < TimeSpan.FromSeconds(2))
            await Task.Delay(50, stop);
        if (!await IsCurrentAsync(source, candidate, stop)) return (Status.StaleContext, null);
        stop.ThrowIfCancellationRequested();

        var launchBudget = AppointmentShareWire.DeliveryDeadline(expiresAt, decidedAt) - DateTimeOffset.UtcNow;
        if (launchBudget <= TimeSpan.Zero) return (Status.DeadlineExceeded, null);
        using var launchDeadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        launchDeadline.CancelAfter(launchBudget);

        ConsiliumProviderSession session;
        try
        {
            // The human has approved this snapshot. Only now may the provider start.
            session = await Task.Run(() => ConsiliumProviderSession.StartAsync(executable, sha256, launchDeadline.Token), launchDeadline.Token);
        }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested && launchDeadline.IsCancellationRequested)
        {
            return (Status.DeadlineExceeded, null);
        }
        catch (Exception error) when (!stop.IsCancellationRequested &&
            error is ArgumentException or FormatException or InvalidOperationException or InvalidDataException or IOException or
                UnauthorizedAccessException or Win32Exception or JsonException or OperationCanceledException)
        {
            return (Status.ProviderOffline, null);
        }

        using (session)
        {
            stop.ThrowIfCancellationRequested();
            if (!await IsCurrentAsync(source, candidate, stop)) return (Status.StaleContext, null);

            var content = candidate.Content.ToWireContent();
            var wire = new AppointmentShareWire(content,
                AppointmentShareContent.ComputeContextSha256(content),
                Encoding.UTF8.GetByteCount(content.GetRawText()),
                capturedAt, requestedAt, session.ProviderInstanceId);

            var exchange = wire.CreateApprovedExchange(decidedAt, DateTimeOffset.UtcNow);
            if (exchange is null) return (Status.DeadlineExceeded, null);

            JsonElement? reply;
            try
            {
                reply = await session.ExchangeAsync(exchange.Value, stop);
            }
            catch (Exception error) when (!stop.IsCancellationRequested &&
                error is IOException or InvalidDataException or InvalidOperationException or TimeoutException or JsonException)
            {
                return (Status.TransportOffline, null);
            }

            if (reply is null) return (Status.InvalidResult, null);
            if (!await IsCurrentAsync(source, candidate, stop)) return (Status.StaleContext, null);
            stop.ThrowIfCancellationRequested();

            var cards = AppointmentShareWire.ReadCards(reply.Value, exchange.Value, candidate.Content, DateTimeOffset.UtcNow);
            return cards is null ? (Status.InvalidResult, null) : (Status.Complete, new Shared(candidate, cards));
        }
    }

    private static bool Confirm(AppointmentShareContent content, DateTimeOffset expiresAt, CancellationToken stop)
    {
        if (DateTimeOffset.UtcNow >= expiresAt) return false;

        using var dialog = new AppointmentShareDialog(content);
        using var timer = new System.Windows.Forms.Timer { Interval = 100 };
        timer.Tick += (_, _) =>
        {
            if (stop.IsCancellationRequested || DateTimeOffset.UtcNow >= expiresAt)
                dialog.DialogResult = DialogResult.Cancel;
        };
        timer.Start();
        return dialog.ShowDialog() == DialogResult.OK &&
            !stop.IsCancellationRequested && DateTimeOffset.UtcNow < expiresAt;
    }

    internal static async Task<NotepadAppointment.ShareCandidate?> ReadCandidateAsync(
        NotepadAppointment source, CancellationToken stop)
    {
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(TimeSpan.FromSeconds(5));
        try
        {
            return await source.ReadShareCandidateAsync(
                DateOnly.FromDateTime(DateTime.Today), TimeZoneInfo.Local, deadline.Token).WaitAsync(deadline.Token);
        }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested)
        {
            return null;
        }
    }

    private static async Task<bool> IsCurrentAsync(
        NotepadAppointment source, NotepadAppointment.ShareCandidate candidate, CancellationToken stop) =>
        await ReadCandidateAsync(source, stop) == candidate && source.IsForeground();
}
