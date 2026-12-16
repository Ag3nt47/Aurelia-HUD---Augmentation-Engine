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
    public readonly record struct DocumentKey(IntPtr Window, uint ProcessId, string Document);

    private const uint QueryLimitedInformation = 0x1000;
    private const string NotepadPackage = "Microsoft.WindowsNotepad_8wekyb3d8bbwe";
    private static int scanInProgress;
    private readonly IntPtr window;
    private readonly uint processId;
    private readonly bool tabbed;

    public IntPtr Window => window;
    public DocumentKey Key { get; }

    private NotepadAppointment(IntPtr window, uint processId, bool tabbed, string document)
    {
        this.window = window;
        this.processId = processId;
        this.tabbed = tabbed;
        Key = new DocumentKey(window, processId, document);
    }

    public static NotepadAppointment? FromForeground()
    {
        IntPtr window = GetForegroundWindow();
        if (window == IntPtr.Zero || GetWindowThreadProcessId(window, out uint pid) == 0)
            return null;

        using var process = OpenProcess(QueryLimitedInformation, false, pid);
        if (process.IsInvalid || !IsWindowsNotepad(process, out bool tabbed)) return null;
        string? document = ReadDocumentKey(window, pid, tabbed);
        if (document is null) return null;

        var target = new NotepadAppointment(window, pid, tabbed, document);
        return target.IsForeground() ? target : null;
    }

    private static bool IsWindowsNotepad(SafeProcessHandle process, out bool tabbed)
    {
        tabbed = false;
        var identity = new StringBuilder(256);
        uint length = (uint)identity.Capacity;
        if (GetPackageFamilyName(process, ref length, identity) == 0)
        {
            tabbed = string.Equals(identity.ToString(), NotepadPackage, StringComparison.OrdinalIgnoreCase);
            return tabbed;
        }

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

    public bool IsForeground() =>
        GetForegroundWindow() == window &&
        GetWindowThreadProcessId(window, out uint currentId) != 0 &&
        currentId == processId;

    public bool IsCurrent() => IsForeground() &&
        string.Equals(Key.Document, ReadDocumentKey(window, processId, tabbed), StringComparison.Ordinal) &&
        IsForeground();

    private static string? ReadDocumentKey(IntPtr window, uint processId, bool tabbed)
    {
        if (!tabbed)
        {
            var title = new StringBuilder(1024);
            return GetWindowText(window, title, title.Capacity) > 0 ? title.ToString() : null;
        }

        try
        {
            var selectedTab = new AndCondition(
                new PropertyCondition(AutomationElement.ProcessIdProperty, (int)processId),
                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TabItem),
                new PropertyCondition(SelectionItemPattern.IsSelectedProperty, true));
            var selected = AutomationElement.FromHandle(window)?.FindAll(TreeScope.Descendants, selectedTab);
            int[]? identity = selected is { Count: 1 } ? selected[0].GetRuntimeId() : null;
            return identity is { Length: > 0 } ? string.Join(",", identity) : null;
        }
        catch (Exception error) when (error is ElementNotAvailableException or COMException or InvalidOperationException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    public async Task<(Appointment? Match, bool UsedOcr)> ReadAsync(
        DateOnly today, CancellationToken stop)
    {
        if (Interlocked.CompareExchange(ref scanInProgress, 1, 0) != 0)
            throw new InvalidOperationException("A Notepad scan is already in progress.");

        try
        {
            string? text = await Task.Run(() => ReadFocusedText(stop), stop).ConfigureAwait(false);
            stop.ThrowIfCancellationRequested();
            if (!await Task.Run(IsCurrent, stop).ConfigureAwait(false)) return (null, false);

            Appointment? match = text is null ? null : Appointment.Read(text, today);
            if (match is not null) return (match, false);

            string captured = await LocalOcr.ReadClientAsync(window, stop, IsCurrent)
                .ConfigureAwait(false);
            stop.ThrowIfCancellationRequested();
            return (await Task.Run(IsCurrent, stop).ConfigureAwait(false) ? Appointment.Read(captured, today) : null, true);
        }
        finally
        {
            Volatile.Write(ref scanInProgress, 0);
        }
    }

    internal sealed record ShareCandidate(string EditorId, AppointmentShareContent Content);

    public Task<ShareCandidate?> ReadShareCandidateAsync(DateOnly today, TimeZoneInfo zone, CancellationToken stop) =>
        Task.Run(() => ReadShareCandidate(today, zone, stop), stop);

    private ShareCandidate? ReadShareCandidate(DateOnly today, TimeZoneInfo zone, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        if (!IsCurrent()) return null;

        try
        {
            if (FindFocusedEditor() is not { } editor || EditorId(editor.Element) is not { } editorId)
                return null;

            var root = AutomationElement.FromHandle(window);
            if (!IsWithinWindow(root, editor.Element, stop) || !IsCurrent()) return null;
            stop.ThrowIfCancellationRequested();

            string text = editor.Pattern.DocumentRange.GetText(4001);
            stop.ThrowIfCancellationRequested();
            if (!IsCurrent() || FindFocusedEditor() is not { } current ||
                EditorId(current.Element) != editorId || !IsForeground() ||
                Appointment.Read(text, today) is not { } appointment)
            {
                return null;
            }

            var content = AppointmentShareContent.Capture(
                appointment.Person, appointment.Address, appointment.Date, appointment.Time, zone);
            return content is null ? null : new ShareCandidate(editorId, content);
        }
        catch (Exception error) when (error is ElementNotAvailableException or COMException or
            ArgumentException or InvalidOperationException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    private static string? EditorId(AutomationElement element) =>
        element.GetRuntimeId() is { Length: > 0 } id ? string.Join(",", id) : null;

    private static bool IsWithinWindow(
        AutomationElement root, AutomationElement element, CancellationToken stop)
    {
        var walker = TreeWalker.RawViewWalker;
        for (AutomationElement? parent = element; parent is not null; parent = walker.GetParent(parent))
        {
            stop.ThrowIfCancellationRequested();
            if (root.Equals(parent)) return true;
        }

        return false;
    }

    private (AutomationElement Element, TextPattern Pattern)? FindFocusedEditor()
    {
        AutomationElement? focused = AutomationElement.FocusedElement;
        if (focused is null) return null;

        var properties = focused.Current;
        if (properties.ProcessId != processId || properties.IsPassword ||
            (properties.ControlType != ControlType.Document && properties.ControlType != ControlType.Edit) ||
            !focused.TryGetCurrentPattern(TextPattern.Pattern, out object pattern))
        {
            return null;
        }

        return (focused, (TextPattern)pattern);
    }

    private string? ReadFocusedText(CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        if (!IsCurrent()) return null;

        try
        {
            var editor = FindFocusedEditor();
            stop.ThrowIfCancellationRequested();
            return editor is { } focused && IsCurrent() ? focused.Pattern.DocumentRange.GetText(4001) : null;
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

    [DllImport("user32.dll", EntryPoint = "GetWindowTextW", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr window, StringBuilder title, int maxLength);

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
