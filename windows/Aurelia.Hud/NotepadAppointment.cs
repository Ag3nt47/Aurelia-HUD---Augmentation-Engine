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
    public readonly record struct DocumentKey(IntPtr Window, uint ProcessId, string Document, string? Editor);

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
        Key = new DocumentKey(window, processId, document, ReadFocusedEditorIdentity());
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
        string.Equals(Key.Editor, ReadFocusedEditorIdentity(), StringComparison.Ordinal) &&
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

    public async Task<AppointmentObservation?> ReadAsync(
        DateOnly today, CancellationToken stop, bool allowOcr = true)
    {
        if (Interlocked.CompareExchange(ref scanInProgress, 1, 0) != 0)
            throw new InvalidOperationException("A Notepad scan is already in progress.");

        try
        {
            string? text = await Task.Run(() => ReadFocusedText(stop), stop).ConfigureAwait(false);
            stop.ThrowIfCancellationRequested();
            if (!await Task.Run(IsCurrent, stop).ConfigureAwait(false)) return null;

            Appointment? match = text is null ? null : Appointment.Read(text, today);
            if (match is not null) return new AppointmentObservation(match, UsedOcr: false);
            if (!allowOcr) return null;

            string captured = await LocalOcr.ReadClientAsync(window, stop, IsCurrent)
                .ConfigureAwait(false);
            stop.ThrowIfCancellationRequested();
            if (!await Task.Run(IsCurrent, stop).ConfigureAwait(false)) return null;
            match = Appointment.Read(captured, today);
            return match is null ? null : new AppointmentObservation(match, UsedOcr: true);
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
        try
        {
            if (Key.Editor is not { } editorId || ReadFocusedText(stop) is not { } text ||
                Appointment.Read(text, today) is not { } appointment)
                return null;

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

    private AutomationElement? FindFocusedEditorElement()
    {
        AutomationElement? focused = AutomationElement.FocusedElement;
        if (focused is null) return null;

        var properties = focused.Current;
        if (properties.ProcessId != processId || properties.IsPassword ||
            (properties.ControlType != ControlType.Document && properties.ControlType != ControlType.Edit))
        {
            return null;
        }

        return focused;
    }

    private string? ReadFocusedEditorIdentity()
    {
        try
        {
            var editor = FindFocusedEditorElement();
            return editor is not null && IsWithinWindow(AutomationElement.FromHandle(window), editor, CancellationToken.None)
                ? EditorId(editor) : null;
        }
        catch (Exception error) when (error is ElementNotAvailableException or COMException or
            ArgumentException or InvalidOperationException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    private string? ReadFocusedText(CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        if (!IsCurrent()) return null;

        try
        {
            var editor = FindFocusedEditorElement();
            if (editor is null || EditorId(editor) is not { } editorId || editorId != Key.Editor ||
                !editor.TryGetCurrentPattern(TextPattern.Pattern, out object pattern) ||
                !IsWithinWindow(AutomationElement.FromHandle(window), editor, stop) || !IsCurrent())
            {
                return null;
            }

            stop.ThrowIfCancellationRequested();
            string text = ((TextPattern)pattern).DocumentRange.GetText(4001);
            stop.ThrowIfCancellationRequested();
            return IsCurrent() && FindFocusedEditorElement() is { } current &&
                EditorId(current) == editorId && current.TryGetCurrentPattern(TextPattern.Pattern, out _) &&
                IsForeground() ? text : null;
        }
        catch (Exception error) when (error is ElementNotAvailableException or COMException or
            ArgumentException or InvalidOperationException or UnauthorizedAccessException)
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

internal sealed record AppointmentObservation(Appointment Match, bool UsedOcr)
{
    public static (TimeSpan Delay, bool AllowOcr) ReadPolicy(AppointmentObservation? displayed) =>
        displayed is { UsedOcr: false } ? (TimeSpan.FromSeconds(1), false) : (TimeSpan.FromSeconds(5), true);

    public static void CheckFixture()
    {
        var appointment = new Appointment(new DateOnly(2026, 12, 17), new TimeOnly(14, 30),
            "Alex Morgan", "alex.morgan@example.com", "719-555-0194", "123 Example St, Sample City, CO");
        var text = new AppointmentObservation(appointment, UsedOcr: false);
        var ocr = new AppointmentObservation(appointment, UsedOcr: true);
        var key = new NotepadAppointment.DocumentKey(new IntPtr(1), 1, "tab-1", "editor-1");
        if (text != new AppointmentObservation(appointment, UsedOcr: false) ||
            text == text with { Match = appointment with { Person = "Morgan Alex" } } ||
            text == text with { Match = appointment with { Email = "morgan@example.com" } } ||
            text == text with { Match = appointment with { Phone = "719-555-0182" } } ||
            key == key with { Editor = "editor-2" } || key == key with { Document = "tab-2" } ||
            ReadPolicy(text) != (TimeSpan.FromSeconds(1), false) ||
            ReadPolicy(ocr) != (TimeSpan.FromSeconds(5), true) ||
            ReadPolicy(null) != (TimeSpan.FromSeconds(5), true))
        {
            throw new InvalidOperationException("Automatic appointment observations lost their source or refresh boundary.");
        }
        Console.WriteLine("PASS: automatic card observations track editor and appointment changes with distinct UIA/OCR refresh intervals.");
    }
}
