using System;
using System.ComponentModel;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Automation;
using System.Windows.Forms;

internal sealed partial class Hud
{
    private sealed record DisplayedShare(
        NotepadAppointment Source, NotepadAppointment.ShareCandidate Candidate, AppointmentCards Cards);

    private readonly AppointmentShortcut shareShortcut;
    private CancellationTokenSource? shareAttempt;
    private CancellationTokenSource? sharedTabCheck;
    private DisplayedShare? displayedShare;

    private async void ShareAppointment()
    {
        if (!timer.Enabled || shareAttempt is not null || preview?.Scanning == true) return;

        string? executable = Environment.GetEnvironmentVariable("AURELIA_CONSILIUM_PROVIDER_PATH");
        string? sha256 = Environment.GetEnvironmentVariable("AURELIA_CONSILIUM_PROVIDER_SHA256");
        if (string.IsNullOrWhiteSpace(executable) || string.IsNullOrWhiteSpace(sha256))
        {
            ShowShareStatus(AppointmentShareFlow.Status.ProviderOffline);
            return;
        }

        using var attempt = new CancellationTokenSource();
        shareAttempt = attempt;
        try
        {
            var source = await Task.Run(NotepadAppointment.FromForeground, attempt.Token);
            attempt.Token.ThrowIfCancellationRequested();
            if (source is null)
            {
                ShowShareStatus(AppointmentShareFlow.Status.NoAppointment);
                return;
            }

            CloseSharedCards();
            var (status, result) = await AppointmentShareFlow.ShareAsync(source, executable, sha256, attempt.Token);
            attempt.Token.ThrowIfCancellationRequested();
            if (result is null)
            {
                ShowShareStatus(status);
                return;
            }

            if (!source.IsForeground())
            {
                ShowShareStatus(AppointmentShareFlow.Status.StaleContext);
                return;
            }

            if (!DateTimeOffset.TryParse(result.Cards.StartsAt, CultureInfo.InvariantCulture,
                DateTimeStyles.None, out var startsAt))
            {
                ShowShareStatus(AppointmentShareFlow.Status.InvalidResult);
                return;
            }

            if (observedSource?.Key != source.Key) SelectSource(source);
            CloseAutomaticCards();
            var match = new Appointment(DateOnly.FromDateTime(startsAt.DateTime),
                TimeOnly.FromDateTime(startsAt.DateTime), result.Cards.Person,
                string.Empty, string.Empty, result.Cards.Place);
            var cards = new AppointmentCards(match, source.Window);
            displayedShare = new DisplayedShare(source, result.Candidate, cards);
            cards.Closed += (_, _) =>
            {
                if (!ReferenceEquals(displayedShare?.Cards, cards)) return;
                displayedShare = null;
                sharedTabCheck?.Cancel();
                suppressedSource = source.Key;
            };
            cards.Open();
        }
        catch (OperationCanceledException) when (attempt.IsCancellationRequested) { }
        catch (Exception error) when (IsAppointmentUiFailure(error))
        {
            CloseSharedCards();
            if (!attempt.IsCancellationRequested)
                ShowShareStatus(AppointmentShareFlow.Status.InvalidResult);
        }
        finally
        {
            shareAttempt = null;
        }
    }

    private async Task RefreshAppointmentsAsync()
    {
        if (!timer.Enabled || shareAttempt is not null || sharedTabCheck is not null) return;

        var displayed = displayedShare;
        if (displayed is null)
        {
            await DetectAppointmentAsync();
            return;
        }

        using var check = new CancellationTokenSource();
        sharedTabCheck = check;
        try
        {
            var current = await AppointmentShareFlow.ReadCandidateAsync(displayed.Source, check.Token);
            if (ReferenceEquals(displayedShare, displayed) &&
                (current != displayed.Candidate || !displayed.Source.IsForeground()))
            {
                CloseSharedCards();
            }
        }
        catch (OperationCanceledException) when (check.IsCancellationRequested) { }
        catch (Exception error) when (IsAppointmentUiFailure(error))
        {
            if (ReferenceEquals(displayedShare, displayed)) CloseSharedCards();
        }
        finally
        {
            sharedTabCheck = null;
        }
    }

    private void CloseSharedCards()
    {
        sharedTabCheck?.Cancel();
        var displayed = displayedShare;
        displayedShare = null;
        displayed?.Cards.Dispose();
    }

    private static bool IsAppointmentUiFailure(Exception error) => error is
        ArgumentException or InvalidOperationException or UnauthorizedAccessException or Win32Exception or
        COMException or ElementNotAvailableException;

    private void ShowShareStatus(AppointmentShareFlow.Status status)
    {
        string message = status switch
        {
            AppointmentShareFlow.Status.NoAppointment => "Focus a Notepad appointment with a person, address, date, and time.",
            AppointmentShareFlow.Status.ApprovalDenied => "Sharing canceled. Local previews are available.",
            AppointmentShareFlow.Status.StaleContext => "The Notepad appointment changed. Share it again to get new cards.",
            AppointmentShareFlow.Status.ProviderOffline => "Consilium is unavailable. Local previews are available.",
            AppointmentShareFlow.Status.TransportOffline => "The Consilium connection closed or timed out. Local previews are available.",
            AppointmentShareFlow.Status.DeadlineExceeded => "The approval expired. Share the appointment again.",
            _ => "Consilium did not return matching appointment cards. Local previews are available."
        };
        tray.ShowBalloonTip(5000, "Aurelia appointment", message, ToolTipIcon.Info);
    }
}
