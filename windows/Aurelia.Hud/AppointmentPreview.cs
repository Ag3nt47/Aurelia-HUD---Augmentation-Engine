using System;
using System.Drawing;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed record Appointment(
    DateOnly Date, TimeOnly Time, string Person, string Email, string Phone, string Address)
{
    private static readonly Regex Pattern = new(
        """
        \b(?<weekday>Mon(?:day)?|Tue(?:sday)?|Wed(?:nesday)?|Thu(?:rsday)?|
          Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?),?\s+
        (?<month>[A-Z]{3,9})\.?\s+(?<day>[0-9]{1,2})(?:,\s*(?<year>[0-9]{4}))?
        (?:\s+(?:sync|meeting))?\s+at\s+(?<time>[0-9]{1,2}:[0-9]{2})\s+with\s+
        (?<person>\p{L}[\p{L}'.-]*(?:\s+\p{L}[\p{L}'.-]*){1,3})(?:\s*\(\s*|\s+)
        (?<email>[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})\s*(?:\|\s*)?
        (?<phone>(?:\([0-9]{3}\)|[0-9]{3})[\s.-]*[0-9]{3}[\s.-]*[0-9]{4})\s*\)?\s+
        at\s+(?<street>[0-9]{1,6}\s+[\p{L}0-9.' -]+),\s*
        (?<city>[\p{L}.' -]+),\s*(?<state>[A-Z]{2})\b
        """,
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.IgnorePatternWhitespace,
        TimeSpan.FromMilliseconds(100));

    public static Appointment? Read(string text, DateOnly today)
    {
        if (text.Length > 4000) return null;
        Match match = Pattern.Match(text);
        if (!match.Success) return null;

        string Field(string name) => match.Groups[name].Value;
        var culture = CultureInfo.InvariantCulture;
        string[] dateFormats = ["MMM d yyyy", "MMMM d yyyy"];
        bool ReadDate(int year, out DateOnly date) =>
            DateOnly.TryParseExact($"{Field("month")} {Field("day")} {year}", dateFormats,
                culture, DateTimeStyles.None, out date);

        DateOnly date;
        if (int.TryParse(Field("year"), NumberStyles.None, culture, out int year))
        {
            if (!ReadDate(year, out date)) return null;
        }
        else if ((!ReadDate(today.Year, out date) || date < today) &&
                 !ReadDate(today.Year + 1, out date))
        {
            return null;
        }

        if (!date.DayOfWeek.ToString().StartsWith(Field("weekday"), StringComparison.OrdinalIgnoreCase) ||
            !TimeOnly.TryParseExact(Field("time"), "H:mm", culture, DateTimeStyles.None, out TimeOnly time))
        {
            return null;
        }

        string phone = new(Field("phone").Where(char.IsAsciiDigit).ToArray());
        return new Appointment(date, time, Field("person"), Field("email"),
            $"{phone[..3]}-{phone[3..6]}-{phone[6..]}",
            $"{Field("street")}, {Field("city")}, {Field("state").ToUpperInvariant()}");
    }
}

internal sealed class AppointmentPreview : Form
{
    private const string Fixture =
        "Thursday, Dec 17, 2026 at 14:30 with Alex Morgan\r\n" +
        "alex.morgan@example.com | 719-555-0194\r\n" +
        "at 123 Example St, Sample City, CO.";
    private static readonly DateOnly FixtureToday = new(2026, 12, 14);
    private readonly Font previewFont = new("Segoe UI", 18);
    private readonly FlowLayoutPanel rows = new()
    {
        Dock = DockStyle.Fill,
        FlowDirection = FlowDirection.TopDown,
        WrapContents = false,
        AutoScroll = true,
        Padding = new Padding(24)
    };
    private readonly NotepadAppointment? source;
    private readonly CancellationTokenSource lifetime = new();
    private readonly Label status;

    public bool Scanning { get; private set; } = true;
    public bool IsSynthetic => source is null;
    protected override bool ShowWithoutActivation => !IsSynthetic;
    private readonly Label sample;

    public AppointmentPreview(NotepadAppointment? source = null)
    {
        this.source = source;
        Text = IsSynthetic ? "Aurelia | Synthetic appointment" : "Aurelia | Notepad appointment";
        TopMost = !IsSynthetic;
        ClientSize = new Size(880, 340);
        StartPosition = FormStartPosition.CenterScreen;
        ShowInTaskbar = false;
        BackColor = Color.White;
        ForeColor = Color.FromArgb(17, 38, 45);
        Font = previewFont;
        status = AddRow(IsSynthetic ? "Reading synthetic appointment locally" : "Scanning Notepad locally");
        sample = AddRow(IsSynthetic ? Fixture : string.Empty);
        sample.Visible = IsSynthetic;
        Controls.Add(rows);
    }

    public void Open()
    {
        Shown += async (_, _) =>
        {
            try
            {
                await ScanAsync();
            }
            catch (Exception)
            {
                if (IsDisposed || Disposing) return;
                sample.Hide();
                status.Text = IsSynthetic
                    ? "Aurelia could not read the synthetic appointment."
                    : "No appointment recovered. Keep the Notepad document in focus while scanning.";
            }
            finally
            {
                Scanning = false;
            }
        };
        Show();
    }

    private async Task ScanAsync()
    {
        Refresh();
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token);
        deadline.CancelAfter(TimeSpan.FromSeconds(8));
        CancellationToken stop = deadline.Token;

        Appointment? match;
        string heading;
        if (source is null)
        {
            string text = await LocalOcr.ReadClientAsync(Handle, stop).WaitAsync(stop);
            match = Appointment.Read(text, FixtureToday);
            heading = "Synthetic appointment";
        }
        else
        {
            DateOnly today = DateOnly.FromDateTime(DateTime.Today);
            var result = await source.ReadAsync(today, stop).WaitAsync(stop);
            if (!await Task.Run(source.IsCurrent, stop).WaitAsync(stop))
            {
                if (!IsDisposed && !Disposing) Close();
                return;
            }
            match = result?.Match;
            heading = result?.UsedOcr == true ? "Appointment from Notepad OCR" : "Appointment from Notepad text";
        }

        stop.ThrowIfCancellationRequested();
        if (IsDisposed || Disposing) return;
        if (match is null)
            throw new InvalidOperationException("The captured text did not match the appointment format.");

        sample.Hide();
        status.Text = heading;
        AddRow(FormattableString.Invariant(
            $"Calendar\r\nSync with {match.Person} | {match.Date:ddd, MMM d, yyyy} at {match.Time:HH:mm}"));
        AddRow($"Map\r\n{match.Address}");
        AddRow($"Contact\r\n{match.Person} | {match.Email} | {match.Phone}");
    }

    private Label AddRow(string value)
    {
        var label = new Label { Text = value, AutoSize = true, Margin = new Padding(0, 0, 0, 12) };
        rows.Controls.Add(label);
        return label;
    }

    protected override void Dispose(bool disposing)
    {
        bool release = disposing && !IsDisposed;
        if (release) lifetime.Cancel();
        base.Dispose(disposing);
        if (release)
        {
            lifetime.Dispose();
            previewFont.Dispose();
        }
    }

    public static void CheckFixture()
    {
        const string prose = "Confirming our Thursday, Dec 17 sync at 14:30 with Alex Morgan " +
            "(alex.morgan@example.com | 719-555-0194) at 123 Example St, Sample City, CO.";
        if (Appointment.Read(prose, FixtureToday)?.Date != new DateOnly(2026, 12, 17) ||
            Appointment.Read(prose.Replace("Thursday", "Friday"), FixtureToday) is not null)
        {
            throw new InvalidOperationException("Appointment date parsing did not validate the weekday.");
        }

        const string expectedPerson = "Alex Morgan";
        const string expectedEmail = "alex.morgan@example.com";
        if (Appointment.Read(Fixture, FixtureToday) is not
                { Person: expectedPerson, Email: expectedEmail } ||
            Appointment.Read(Fixture.Replace("\r\n", " "), FixtureToday) is not
                { Person: expectedPerson, Email: expectedEmail } ||
            Appointment.Read(prose, FixtureToday) is not
                { Person: expectedPerson, Email: expectedEmail })
        {
            throw new InvalidOperationException("The parser split the appointment name or email incorrectly.");
        }

        using var preview = new AppointmentPreview();
        Exception? failure = null;
        preview.Shown += async (_, _) =>
        {
            try
            {
                await preview.ScanAsync();
                string[] expected =
                [
                    "Synthetic appointment",
                    "Calendar\r\nSync with Alex Morgan | Thu, Dec 17, 2026 at 14:30",
                    "Map\r\n123 Example St, Sample City, CO",
                    "Contact\r\nAlex Morgan | alex.morgan@example.com | 719-555-0194"
                ];
                var visible = preview.rows.Controls.OfType<Label>()
                    .Where(label => label.Visible).Select(label => label.Text).ToArray();
                if (!visible.SequenceEqual(expected, StringComparer.Ordinal))
                {
                    Console.WriteLine("Expected cards: " + System.Text.Json.JsonSerializer.Serialize(expected));
                    Console.WriteLine("Rendered cards: " + System.Text.Json.JsonSerializer.Serialize(visible));
                    throw new InvalidOperationException("The visible cards did not match the synthetic appointment.");
                }
            }
            catch (Exception error)
            {
                failure = error;
            }
            finally
            {
                preview.Close();
            }
        };

        Application.Run(preview);
        if (failure is not null)
            throw new InvalidOperationException("Appointment preview smoke check failed.", failure);
        Console.WriteLine("PASS: captured appointment pixels populated the Calendar, Map and Contact cards.");
    }
}
