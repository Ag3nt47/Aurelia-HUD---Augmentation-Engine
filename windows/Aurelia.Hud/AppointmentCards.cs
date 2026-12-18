using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Forms;

internal sealed class AppointmentCards : IDisposable
{
    private const int Gap = 12;
    private readonly List<AppointmentCard> windows;
    private bool closing;

    public event EventHandler? Closed;

    public AppointmentCards(Appointment appointment, IntPtr sourceWindow)
    {
        Rectangle working = Screen.FromHandle(sourceWindow).WorkingArea;
        Rectangle source = SourceBounds(sourceWindow, working);
        int width = Math.Min(420, Math.Max(300, working.Width / 3));
        int height = Math.Min(150, Math.Max(110, (working.Height - Gap * 4) / 4));
        int totalHeight = height * 3 + Gap * 2;
        int x = source.Right + Gap;
        if (x + width > working.Right) x = source.Left - width - Gap;
        if (x < working.Left) x = working.Right - width;
        int y = Math.Clamp(source.Top, working.Top, Math.Max(working.Top, working.Bottom - totalHeight));

        windows =
        [
            new AppointmentCard("Calendar",
                FormattableString.Invariant($"Sync with {appointment.Person}\r\n{appointment.Date:ddd, MMM d, yyyy} at {appointment.Time:HH:mm}")),
            new AppointmentCard("Map", appointment.Address),
            new AppointmentCard("Contact", $"{appointment.Person}\r\n{appointment.Email}\r\n{appointment.Phone}")
        ];
        for (int index = 0; index < windows.Count; index++)
        {
            AppointmentCard window = windows[index];
            window.Bounds = new Rectangle(x, y + index * (height + Gap), width, height);
            window.FormClosed += CardClosed;
        }
    }

    public void Open()
    {
        foreach (AppointmentCard window in windows) window.Show();
    }

    public void Close() => CloseCore(null);

    private void CloseCore(AppointmentCard? alreadyClosed)
    {
        if (closing) return;
        closing = true;
        foreach (AppointmentCard window in windows)
        {
            window.FormClosed -= CardClosed;
            if (!ReferenceEquals(window, alreadyClosed) && !window.IsDisposed) window.Close();
        }
        Closed?.Invoke(this, EventArgs.Empty);
    }

    private void CardClosed(object? sender, FormClosedEventArgs e) =>
        CloseCore(sender as AppointmentCard);

    public void Dispose()
    {
        Close();
        foreach (AppointmentCard window in windows) window.Dispose();
    }

    private static Rectangle SourceBounds(IntPtr sourceWindow, Rectangle working)
    {
        if (sourceWindow != IntPtr.Zero && GetWindowRect(sourceWindow, out NativeRectangle value))
        {
            var bounds = Rectangle.FromLTRB(value.Left, value.Top, value.Right, value.Bottom);
            if (bounds.Width > 0 && bounds.Height > 0) return bounds;
        }
        return new Rectangle(working.Left + working.Width / 4, working.Top,
            working.Width / 2, working.Height);
    }

    public static void CheckFixture()
    {
        var fixture = new Appointment(new DateOnly(2026, 12, 17), new TimeOnly(14, 30),
            "Alex Morgan", "alex.morgan@example.com", "719-555-0194",
            "123 Example St, Sample City, CO");
        using var cards = new AppointmentCards(fixture, IntPtr.Zero);
        string[] expected = ["Calendar", "Map", "Contact"];
        if (!cards.windows.Select(window => window.Text.Replace("Aurelia | ", string.Empty))
                .SequenceEqual(expected, StringComparer.Ordinal) ||
            cards.windows.Select(window => window.Bounds).Distinct().Count() != 3)
        {
            throw new InvalidOperationException("Automatic appointment cards were not separate side windows.");
        }
        Console.WriteLine("PASS: automatic Calendar, Map and Contact cards are separate non-activating windows.");
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeRectangle
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetWindowRect(IntPtr window, out NativeRectangle bounds);
}

internal sealed class AppointmentCard : Form
{
    private const int ToolWindow = 0x80;
    private const int NoActivate = 0x08000000;
    private readonly Font headingFont = new("Segoe UI Semibold", 15);
    private readonly Font bodyFont = new("Segoe UI", 11);

    protected override bool ShowWithoutActivation => true;

    protected override CreateParams CreateParams
    {
        get
        {
            CreateParams parameters = base.CreateParams;
            parameters.ExStyle |= ToolWindow | NoActivate;
            return parameters;
        }
    }

    public AppointmentCard(string title, string body)
    {
        Text = $"Aurelia | {title}";
        FormBorderStyle = FormBorderStyle.FixedToolWindow;
        StartPosition = FormStartPosition.Manual;
        ShowInTaskbar = false;
        TopMost = true;
        BackColor = Color.White;
        ForeColor = Color.FromArgb(17, 38, 45);
        Padding = new Padding(18);
        Controls.Add(new Label
        {
            Text = body,
            Dock = DockStyle.Fill,
            AutoEllipsis = true,
            Font = bodyFont,
            TextAlign = ContentAlignment.MiddleLeft
        });
        Controls.Add(new Label
        {
            Text = title,
            Dock = DockStyle.Top,
            Height = 32,
            Font = headingFont,
            ForeColor = Color.FromArgb(0, 114, 122)
        });
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            headingFont.Dispose();
            bodyFont.Dispose();
        }
        base.Dispose(disposing);
    }
}
