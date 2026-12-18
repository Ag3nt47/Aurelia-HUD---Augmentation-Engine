using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Security.Cryptography;

internal static class LocalOcr
{
    private const uint ClientOnly = 1;
    private const long MaxClientPixels = 8_500_000;

    private static int scanInProgress;

    public static async Task<string> ReadClientAsync(
        IntPtr window, CancellationToken stop = default, Func<bool>? stillSelected = null)
    {
        if (Interlocked.CompareExchange(ref scanInProgress, 1, 0) != 0)
            throw new InvalidOperationException("A window scan is already in progress.");

        try
        {
            return await Task.Run(() => ReadClientCoreAsync(window, stop, stillSelected), stop)
                .ConfigureAwait(false);
        }
        finally
        {
            Volatile.Write(ref scanInProgress, 0);
        }
    }

    private static async Task<string> ReadClientCoreAsync(
        IntPtr window, CancellationToken stop, Func<bool>? stillSelected)
    {
        var engine = OcrEngine.TryCreateFromUserProfileLanguages()
            ?? throw new InvalidOperationException("Install a Windows OCR language pack to scan a window.");

        stop.ThrowIfCancellationRequested();
        if (stillSelected?.Invoke() == false) return string.Empty;
        using var frame = CaptureClient(window);
        stop.ThrowIfCancellationRequested();
        if (stillSelected?.Invoke() == false) return string.Empty;
        using var image = new SoftwareBitmap(
            BitmapPixelFormat.Bgra8, frame.Width, frame.Height, BitmapAlphaMode.Ignore);
        image.CopyFromBuffer(CryptographicBuffer.CreateFromByteArray(ReadPixels(frame)));
        stop.ThrowIfCancellationRequested();
        var result = await engine.RecognizeAsync(image);
        stop.ThrowIfCancellationRequested();
        if (stillSelected?.Invoke() == false) return string.Empty;

        var lines = new string[result.Lines.Count];
        for (int index = 0; index < lines.Length; index++)
            lines[index] = result.Lines[index].Text;
        return string.Join(Environment.NewLine, lines);
    }

    private static Bitmap CaptureClient(IntPtr window)
    {
        if (window == IntPtr.Zero || !IsWindowVisible(window) || IsIconic(window) ||
            !GetClientRect(window, out ClientRect client))
        {
            throw new InvalidOperationException("The selected window is unavailable.");
        }

        int width = client.Right - client.Left;
        int height = client.Bottom - client.Top;
        if (width <= 0 || height <= 0 ||
            (uint)width > OcrEngine.MaxImageDimension || (uint)height > OcrEngine.MaxImageDimension ||
            (long)width * height > MaxClientPixels)
        {
            throw new InvalidOperationException("The selected window is outside the OCR size limits.");
        }

        var frame = new Bitmap(width, height, PixelFormat.Format32bppArgb);
        try
        {
            using var graphics = Graphics.FromImage(frame);
            IntPtr dc = graphics.GetHdc();
            try
            {
                if (!PrintWindow(window, dc, ClientOnly))
                    throw new InvalidOperationException("The selected window could not be captured.");
            }
            finally
            {
                graphics.ReleaseHdc(dc);
            }
            return frame;
        }
        catch
        {
            frame.Dispose();
            throw;
        }
    }

    private static byte[] ReadPixels(Bitmap frame)
    {
        var area = new Rectangle(Point.Empty, frame.Size);
        var locked = frame.LockBits(area, ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
        try
        {
            int rowBytes = frame.Width * 4;
            var pixels = new byte[rowBytes * frame.Height];
            for (int row = 0; row < frame.Height; row++)
            {
                IntPtr source = IntPtr.Add(locked.Scan0, row * locked.Stride);
                Marshal.Copy(source, pixels, row * rowBytes, rowBytes);
            }
            return pixels;
        }
        finally
        {
            frame.UnlockBits(locked);
        }
    }

    public static void CheckFixture()
    {
        const string expected = "Synthetic appointment";
        var background = Color.FromArgb(218, 239, 250);
        using var fixture = new Form
        {
            Text = "Aurelia OCR smoke check",
            StartPosition = FormStartPosition.CenterScreen,
            ClientSize = new Size(640, 100),
            ShowInTaskbar = false,
            TopMost = true,
            BackColor = background
        };
        using var font = new Font("Segoe UI", 32);
        using var label = new Label
        {
            Text = expected,
            AutoSize = true,
            Location = new Point(20, 18),
            Font = font,
            ForeColor = Color.Black
        };
        fixture.Controls.Add(label);

        Exception? failure = null;
        fixture.Shown += async (_, _) =>
        {
            try
            {
                fixture.Refresh();
                using (var frame = CaptureClient(fixture.Handle))
                {
                    Color sample = frame.GetPixel(frame.Width - 10, frame.Height - 10);
                    if (sample.R != background.R || sample.G != background.G || sample.B != background.B)
                        throw new InvalidOperationException("The captured client pixels did not match the fixture.");
                }

                string text = await ReadClientAsync(fixture.Handle).WaitAsync(TimeSpan.FromSeconds(8));
                if (!string.Equals(text, expected, StringComparison.Ordinal))
                    throw new InvalidOperationException("OCR did not recover the synthetic appointment.");
            }
            catch (Exception error)
            {
                failure = error;
            }
            finally
            {
                fixture.Close();
            }
        };

        Application.Run(fixture);
        if (failure is not null)
            throw new InvalidOperationException("Local OCR smoke check failed.", failure);
        Console.WriteLine("PASS: the HUD recovered the synthetic appointment from captured client pixels.");
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ClientRect
    {
        public int Left, Top, Right, Bottom;
    }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsWindowVisible(IntPtr window);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsIconic(IntPtr window);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetClientRect(IntPtr window, out ClientRect rect);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
}