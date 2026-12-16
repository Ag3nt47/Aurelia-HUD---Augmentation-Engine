using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Automation;
using Microsoft.Win32.SafeHandles;

internal sealed class NotepadAppointment
{
    private const uint QueryLimitedInformation = 0x1000;
    private const string NotepadPackage = "Microsoft.WindowsNotepad_8wekyb3d8bbwe";
    private static int scanInProgress;
    private readonly IntPtr window;
    private readonly uint processId;

    public IntPtr Window => window;

    private NotepadAppointment(IntPtr window, uint processId)
    {
        this.window = window;
        this.processId = processId;
    }

    public static NotepadAppointment? FromForeground()
    {
        IntPtr window = GetForegroundWindow();
        if (window == IntPtr.Zero || GetWindowThreadProcessId(window, out uint pid) == 0)
            return null;

        using var process = OpenProcess(QueryLimitedInformation, false, pid);
        if (process.IsInvalid || !IsWindowsNotepad(process)) return null;

        var target = new NotepadAppointment(window, pid);
        return target.IsForeground() ? target : null;
    }

    private static bool IsWindowsNotepad(SafeProcessHandle process)
    {
        var identity = new StringBuilder(256);
        uint length = (uint)identity.Capacity;
        if (GetPackageFamilyName(process, ref length, identity) == 0)
            return string.Equals(identity.ToString(), NotepadPackage, StringComparison.OrdinalIgnoreCase);

        var image = new StringBuilder(1024);
        length = (uint)image.Capacity;
        if (!QueryFullProcessImageName(process, 0, image, ref length)) return false;

        string executable = image.ToString();
        string windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
        return string.Equals(executable, Path.Combine(windows, "notepad.exe"),
                   StringComparison.OrdinalIgnoreCase) ||
               string.Equals(executable, Path.Combine(Environment.SystemDirectory, "notepad.exe"),
                   StringComparison.OrdinalIgnoreCase);
    }

    private bool IsForeground() =>
        GetForegroundWindow() == window &&
        GetWindowThreadProcessId(window, out uint currentId) != 0 &&
        currentId == processId;

    public async Task<(Appointment? Match, bool UsedOcr)> ReadAsync(
        DateOnly today, CancellationToken stop)
    {
        if (Interlocked.CompareExchange(ref scanInProgress, 1, 0) != 0)
            throw new InvalidOperationException("A Notepad scan is already in progress.");

        try
        {
            string? text = await Task.Run(() => ReadFocusedText(stop), stop).ConfigureAwait(false);
            stop.ThrowIfCancellationRequested();
            if (!IsForeground()) return (null, false);

            Appointment? match = text is null ? null : Appointment.Read(text, today);
            if (match is not null) return (match, false);

            string captured = await LocalOcr.ReadClientAsync(window, stop, IsForeground)
                .ConfigureAwait(false);
            stop.ThrowIfCancellationRequested();
            return (IsForeground() ? Appointment.Read(captured, today) : null, true);
        }
        finally
        {
            Volatile.Write(ref scanInProgress, 0);
        }
    }

    private string? ReadFocusedText(CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        if (!IsForeground()) return null;

        try
        {
            AutomationElement? focused = AutomationElement.FocusedElement;
            if (focused is null) return null;

            var properties = focused.Current;
            if (properties.ProcessId != processId || properties.IsPassword ||
                (properties.ControlType != ControlType.Document &&
                 properties.ControlType != ControlType.Edit) ||
                !focused.TryGetCurrentPattern(TextPattern.Pattern, out object pattern))
            {
                return null;
            }

            stop.ThrowIfCancellationRequested();
            return IsForeground() ? ((TextPattern)pattern).DocumentRange.GetText(4001) : null;
        }
        catch (Exception error) when (error is ElementNotAvailableException or COMException)
        {
            return null;
        }
    }

    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("kernel32.dll")]
    private static extern SafeProcessHandle OpenProcess(
        uint access, [MarshalAs(UnmanagedType.Bool)] bool inherit, uint processId);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern int GetPackageFamilyName(
        SafeProcessHandle process, ref uint length, StringBuilder name);

    [DllImport("kernel32.dll", EntryPoint = "QueryFullProcessImageNameW", CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool QueryFullProcessImageName(
        SafeProcessHandle process, uint flags, StringBuilder name, ref uint length);
}
