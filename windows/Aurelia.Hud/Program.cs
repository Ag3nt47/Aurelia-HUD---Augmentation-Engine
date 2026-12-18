using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
        Application.EnableVisualStyles();

        bool smoke = args.Length == 1 && args[0] == "--smoke";
        using var hud = new Hud(registerHotkeys: !smoke);
        if (smoke)
        {
            hud.CheckControls();
            HoverProbe.CheckFixture();
            LocalOcr.CheckFixture();
            AppointmentPreview.CheckFixture();
            AppointmentCards.CheckFixture();
            AppointmentShareWire.CheckFixture();
            AppointmentObservation.CheckFixture();
            Hud.CheckAutomationLeaseFixture();
            return;
        }

        Application.Run(hud);
    }
}

internal sealed partial class Hud : ApplicationContext
{
    private readonly StopHotkey hotkey;
    private readonly Reticle reticle = new();
    private readonly HoverTracker hover = new();
    private readonly System.Windows.Forms.Timer timer = new() { Interval = 16 };
    private readonly System.Windows.Forms.Timer appointmentTimer = new() { Interval = 250 };
    private readonly ContextMenuStrip menu = new();
    private readonly ToolStripMenuItem toggle = new("Enable HUD");
    private readonly ToolStripMenuItem appointment = new("Preview synthetic appointment") { Enabled = false };
    private AppointmentPreview? preview;
    private sealed record DisplayedAutomaticAppointment(AppointmentCards Cards, AppointmentObservation Observation);
    private DisplayedAutomaticAppointment? automaticCards;
    private CancellationTokenSource? automaticScan;
    private NotepadAppointment? observedSource;
    private NotepadAppointment.DocumentKey? suppressedSource;
    private NotepadAppointment.DocumentKey? lastScannedSource;
    private long lastScannedAt;
    private int sourceGeneration;
    private bool probingSource;
    private readonly AppointmentShortcut scanShortcut;
    private readonly NotifyIcon tray;

    public Hud(bool registerHotkeys = true)
    {
        hotkey = new StopHotkey(Stop, registerHotkeys);
        toggle.Click += (_, _) =>
        {
            if (timer.Enabled) Stop();
            else Enable();
        };
        timer.Tick += (_, _) => FollowCursor();
        appointmentTimer.Tick += async (_, _) => await RefreshAppointmentsAsync();
        menu.Items.Add(toggle);
        appointment.Click += (_, _) => OpenAppointmentPreview();
        menu.Items.Add(appointment);
        scanShortcut = new AppointmentShortcut(ScanNotepad, registerHotkeys);
        menu.Items.Add(new ToolStripLabel(scanShortcut.Registered
            ? "Scan Notepad: Ctrl+Alt+Shift+F11"
            : "Notepad scan shortcut unavailable"));
        shareShortcut = new AppointmentShortcut(ShareAppointment, registerHotkeys, Keys.F10);
        menu.Items.Add(new ToolStripLabel(shareShortcut.Registered
            ? "Share Notepad appointment: Ctrl+Alt+Shift+F10"
            : "Notepad share shortcut unavailable"));
        menu.Items.Add("Exit", null, (_, _) => ExitThread());
        tray = new NotifyIcon
        {
            Icon = SystemIcons.Application,
            Text = "Aurelia HUD | Stop with Ctrl+Alt+Shift+F12",
            ContextMenuStrip = menu,
            Visible = true
        };
    }

    private void Enable()
    {
        FollowCursor();
        reticle.Show();
        timer.Start();
        appointmentTimer.Start();
        toggle.Text = "Pause HUD";
        appointment.Enabled = true;
        _ = DetectAppointmentAsync();
    }

    private void Stop()
    {
        timer.Stop();
        appointmentTimer.Stop();
        shareAttempt?.Cancel();
        hover.Reset();
        reticle.Hide();
        toggle.Text = "Enable HUD";
        appointment.Enabled = false;
        preview?.Close();
        SelectSource(null);
    }

    private async void ScanNotepad()
    {
        if (!timer.Enabled || shareAttempt is not null ||
            probingSource || automaticScan is not null || preview?.Scanning == true) return;
        var source = await ProbeSourceAsync();
        if (!timer.Enabled || shareAttempt is not null) return;
        if (source is null)
        {
            tray.ShowBalloonTip(2500, "Aurelia", "Focus a Windows Notepad document before scanning.",
                ToolTipIcon.Info);
            return;
        }
        ShowAppointmentPreview(new AppointmentPreview(source));
    }

    private void OpenAppointmentPreview()
    {
        if (!timer.Enabled || shareAttempt is not null) return;
        if (preview is { IsSynthetic: true })
        {
            preview.Activate();
            return;
        }

        ShowAppointmentPreview(new AppointmentPreview());
    }

    private void ShowAppointmentPreview(AppointmentPreview window)
    {
        preview?.Close();
        preview = window;
        window.FormClosed += (_, _) =>
        {
            if (ReferenceEquals(preview, window)) preview = null;
        };
        window.Open();
    }

    private async Task DetectAppointmentAsync()
    {
        if (!timer.Enabled || shareAttempt is not null || probingSource) return;
        NotepadAppointment? source = await ProbeSourceAsync();
        if (source is null || shareAttempt is not null || automaticScan is not null || preview?.Scanning == true ||
            source.Key == suppressedSource)
            return;

        var displayed = automaticCards;
        var policy = AppointmentObservation.ReadPolicy(displayed?.Observation);
        long now = Stopwatch.GetTimestamp();
        if (source.Key == lastScannedSource && Stopwatch.GetElapsedTime(lastScannedAt, now) < policy.Delay)
            return;
        lastScannedSource = source.Key;
        lastScannedAt = now;

        int generation = sourceGeneration;
        var scan = new CancellationTokenSource();
        automaticScan = scan;
        Task? pendingOperation = null;
        try
        {
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(scan.Token);
            deadline.CancelAfter(TimeSpan.FromSeconds(8));
            // Recheck UIA cards without falling back to OCR at the shorter text cadence.
            var read = source.ReadAsync(DateOnly.FromDateTime(DateTime.Today), deadline.Token,
                allowOcr: policy.AllowOcr);
            pendingOperation = read;
            var result = await read.WaitAsync(deadline.Token);
            if (!ReferenceEquals(automaticCards, displayed)) return;
            bool currentSource = false;
            if (result is not null)
            {
                var check = Task.Run(source.IsCurrent, deadline.Token);
                pendingOperation = check;
                currentSource = await check.WaitAsync(deadline.Token);
            }
            if (result is null ||
                !currentSource ||
                !timer.Enabled || shareAttempt is not null || generation != sourceGeneration || !source.IsForeground())
            {
                if (ReferenceEquals(automaticCards, displayed)) CloseAutomaticCards();
                return;
            }

            // A card dismissed during revalidation must not reopen, and a changed source
            // is handled by its own scan. An unchanged appointment keeps its existing windows.
            if (!ReferenceEquals(automaticCards, displayed) || source.Key == suppressedSource ||
                displayed?.Observation == result) return;

            CloseAutomaticCards();
            var cards = new AppointmentCards(result.Match, source.Window);
            var current = new DisplayedAutomaticAppointment(cards, result);
            automaticCards = current;
            cards.Closed += (_, _) =>
            {
                if (!ReferenceEquals(automaticCards, current)) return;
                automaticCards = null;
                suppressedSource = source.Key;
            };
            cards.Open();
        }
        catch (OperationCanceledException)
        {
            // A failed or cancelled recheck must not leave previously displayed fields visible.
            if (generation == sourceGeneration) CloseAutomaticCards();
        }
        catch (Exception)
        {
            // A transient UI Automation/OCR failure is retried after the bounded cooldown.
            if (generation == sourceGeneration) CloseAutomaticCards();
        }
        finally
        {
            // WaitAsync stops waiting at the deadline, but the underlying UIA call may still
            // be running. Keep the single automatic scan lease until that call really exits.
            if (pendingOperation is not null) await DrainAutomationAsync(pendingOperation);
            if (ReferenceEquals(automaticScan, scan)) automaticScan = null;
            if (generation == sourceGeneration) lastScannedAt = Stopwatch.GetTimestamp();
            scan.Dispose();
        }
    }

    private async Task<NotepadAppointment?> ProbeSourceAsync()
    {
        probingSource = true;
        int generation = sourceGeneration;
        var probe = Task.Run(NotepadAppointment.FromForeground);
        try
        {
            NotepadAppointment? source = await probe.WaitAsync(TimeSpan.FromSeconds(2));
            if (!timer.Enabled || generation != sourceGeneration) return null;
            if (source is not null && !source.IsForeground()) source = null;
            if (observedSource?.Key != source?.Key) SelectSource(source);
            return source;
        }
        catch (TimeoutException)
        {
            if (generation == sourceGeneration) SelectSource(null);
            // UI Automation can block in a provider. Keep the probe gate until the original
            // call finishes so repeated timer ticks cannot accumulate worker tasks.
            await DrainAutomationAsync(probe);
            return null;
        }
        finally
        {
            probingSource = false;
        }
    }

    private static async Task DrainAutomationAsync(Task operation)
    {
        try { await operation.ConfigureAwait(false); }
        catch (Exception) { }
    }

    internal static void CheckAutomationLeaseFixture()
    {
        var pending = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        using var deadline = new CancellationTokenSource();
        deadline.Cancel();
        try
        {
            pending.Task.WaitAsync(deadline.Token).GetAwaiter().GetResult();
            throw new InvalidOperationException("A canceled UIA wait unexpectedly completed.");
        }
        catch (OperationCanceledException) { }

        var drain = DrainAutomationAsync(pending.Task);
        if (drain.IsCompleted) throw new InvalidOperationException("The UIA operation was released before it exited.");
        pending.SetResult();
        drain.GetAwaiter().GetResult();
        DrainAutomationAsync(Task.FromException(new InvalidOperationException("fixture provider failure")))
            .GetAwaiter().GetResult();
        Console.WriteLine("PASS: canceled UIA waits retain the operation until it actually exits.");
    }

    private void SelectSource(NotepadAppointment? source)
    {
        sourceGeneration++;
        observedSource = source;
        automaticScan?.Cancel();
        suppressedSource = null;
        lastScannedSource = null;
        if (preview is { IsSynthetic: false }) preview.Close();
        CloseAutomaticCards();
        CloseSharedCards();
    }

    private void CloseAutomaticCards()
    {
        var displayed = automaticCards;
        automaticCards = null;
        displayed?.Cards.Dispose();
    }

    private void FollowCursor()
    {
        if (observedSource is { } source && !source.IsForeground()) SelectSource(null);
        Point pointer = Cursor.Position;
        reticle.Place(pointer, hover.Update(pointer));
    }

    public void CheckControls()
    {
        if (hotkey.Registered || scanShortcut.Registered || shareShortcut.Registered)
            throw new InvalidOperationException("The HUD smoke test must leave global hotkeys alone.");
        CheckState(false);
        toggle.PerformClick();
        CheckState(true);
        hotkey.CheckWindowMessage();
        CheckState(false);
        toggle.PerformClick();
        CheckState(true);
        toggle.PerformClick();
        CheckState(false);
        Console.WriteLine("PASS: starts paused; tray enable, stop message, re-enable and tray pause without registering global hotkeys.");
    }

    private void CheckState(bool active)
    {
        if (reticle.Visible != active || timer.Enabled != active || appointment.Enabled != active ||
            (!active && preview is not null))
            throw new InvalidOperationException($"Unexpected HUD state. Expected active={active}.");
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            Stop();
            scanShortcut.Dispose();
            shareShortcut.Dispose();
            hotkey.Dispose();
            appointmentTimer.Dispose();
            timer.Dispose();
            reticle.Dispose();
            tray.Dispose();
            menu.Dispose();
        }
        base.Dispose(disposing);
    }
}

internal sealed class Reticle : Form
{
    private const int ToolWindow = 0x80;
    private const int ClickThrough = 0x20;
    private const int Layered = 0x80000;
    private const int NoActivate = 0x08000000;
    private const int RingSize = 44;
    private string? label;

    public Reticle()
    {
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        ShowInTaskbar = false;
        TopMost = true;
        ClientSize = new Size(RingSize, RingSize);
        BackColor = TransparencyKey = Color.Magenta;
        DoubleBuffered = true;
    }

    protected override bool ShowWithoutActivation => true;

    protected override CreateParams CreateParams
    {
        get
        {
            CreateParams parameters = base.CreateParams;
            parameters.ExStyle |= ToolWindow | Layered | ClickThrough | NoActivate;
            return parameters;
        }
    }

    public void Place(Point pointer, HoverTarget? target)
    {
        Rectangle nextBounds = target is HoverTarget hit
            ? Rectangle.Inflate(hit.Bounds, 6, 6)
            : new Rectangle(pointer.X - RingSize / 2, pointer.Y - RingSize / 2, RingSize, RingSize);

        string? nextLabel = target?.Label;
        bool repaint = nextLabel != label || nextBounds.Size != Size;
        label = nextLabel;
        if (Bounds != nextBounds) Bounds = nextBounds;
        if (repaint) Invalidate();
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        using var outline = new Pen(Color.FromArgb(17, 38, 45), 4);
        using var accent = new Pen(Color.FromArgb(102, 237, 247), 2);
        if (label is not null)
        {
            var frame = new Rectangle(3, 3, ClientSize.Width - 7, ClientSize.Height - 7);
            e.Graphics.DrawRectangle(outline, frame);
            e.Graphics.DrawRectangle(accent, frame);
            if (frame.Width >= 38 && frame.Height >= 18)
            {
                var tag = new Rectangle(frame.X + 2, frame.Y + 2, 34, 16);
                using var fill = new SolidBrush(Color.FromArgb(17, 38, 45));
                e.Graphics.FillRectangle(fill, tag);
                TextRenderer.DrawText(e.Graphics, label, SystemFonts.MessageBoxFont, tag,
                    accent.Color, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            }
            return;
        }

        var ring = new Rectangle(7, 7, ClientSize.Width - 14, ClientSize.Height - 14);
        for (int angle = 20; angle < 360; angle += 90)
        {
            e.Graphics.DrawArc(outline, ring, angle, 50);
            e.Graphics.DrawArc(accent, ring, angle, 50);
        }
    }
}

internal sealed class StopHotkey : NativeWindow, IDisposable
{
    private const int Id = 1;
    private const int HotkeyMessage = 0x0312;
    private const uint AltCtrlShiftNoRepeat = 0x4007;
    private readonly Action stop;

    public StopHotkey(Action stop, bool register = true)
    {
        this.stop = stop;
        CreateHandle(new CreateParams { Parent = new IntPtr(-3) });
        if (!register) return;
        if (!RegisterHotKey(Handle, Id, AltCtrlShiftNoRepeat, (uint)Keys.F12))
        {
            int error = Marshal.GetLastWin32Error();
            DestroyHandle();
            throw new Win32Exception(error, "Could not register Ctrl+Alt+Shift+F12.");
        }
        Registered = true;
    }

    public bool Registered { get; }

    public void CheckWindowMessage() =>
        SendMessage(Handle, HotkeyMessage, new IntPtr(Id), IntPtr.Zero);

    protected override void WndProc(ref Message message)
    {
        if (message.Msg == HotkeyMessage && message.WParam == new IntPtr(Id))
            stop();
        else
            base.WndProc(ref message);
    }

    public void Dispose()
    {
        if (Handle == IntPtr.Zero) return;
        if (Registered) UnregisterHotKey(Handle, Id);
        DestroyHandle();
    }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool RegisterHotKey(IntPtr window, int id, uint modifiers, uint key);

    [DllImport("user32.dll")]
    private static extern bool UnregisterHotKey(IntPtr window, int id);

    [DllImport("user32.dll", EntryPoint = "SendMessageW")]
    private static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);
}
internal sealed class AppointmentShortcut : NativeWindow, IDisposable
{
    private const int HotkeyId = 1;
    private const int HotkeyMessage = 0x0312;
    private const uint CtrlAltShiftNoRepeat = 0x4007;
    private readonly Action scan;

    public AppointmentShortcut(Action scan, bool register = true, Keys key = Keys.F11)
    {
        this.scan = scan;
        if (!register) return;
        CreateHandle(new CreateParams { Parent = new IntPtr(-3) });
        Registered = RegisterHotKey(Handle, HotkeyId, CtrlAltShiftNoRepeat, (uint)key);
        if (!Registered) DestroyHandle();
    }

    public bool Registered { get; }

    protected override void WndProc(ref Message message)
    {
        if (message.Msg == HotkeyMessage && message.WParam == new IntPtr(HotkeyId))
        {
            scan();
            return;
        }
        base.WndProc(ref message);
    }

    public void Dispose()
    {
        if (Handle == IntPtr.Zero) return;
        UnregisterHotKey(Handle, HotkeyId);
        DestroyHandle();
    }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool RegisterHotKey(IntPtr window, int id, uint modifiers, uint key);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool UnregisterHotKey(IntPtr window, int id);
}
