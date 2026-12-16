using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Automation;
using System.Windows.Forms;

internal readonly record struct HoverTarget(Rectangle Bounds, string Label);

internal sealed class HoverTracker
{
    private const int DwellMs = 150;
    private const int ProbeIntervalMs = 250;
    private const int ResultLifetimeMs = 1000;

    private Point anchor;
    private IntPtr foreground;
    private long settledAt;
    private long nextProbe;
    private long expiresAt;
    private int generation;
    private HoverTarget? target;
    private Task<HoverTarget?>? pending;
    private (Point Pointer, IntPtr Foreground, int Generation, long StartedAt) sample;

    public HoverTarget? Update(Point pointer)
    {
        long now = Environment.TickCount64;
        IntPtr currentWindow = GetForegroundWindow();
        if (currentWindow != foreground)
        {
            foreground = currentWindow;
            target = null;
            anchor = pointer;
            settledAt = now;
        }
        else if (!IsNear(pointer, anchor))
        {
            anchor = pointer;
            settledAt = now;
        }

        if (target is HoverTarget previous &&
            (now >= expiresAt || !previous.Bounds.Contains(pointer)))
        {
            target = null;
        }

        if (pending is { IsCompleted: true })
        {
            if (pending.IsFaulted) _ = pending.Exception;
            if (sample.Generation == generation && sample.Foreground == foreground &&
                now - sample.StartedAt < ResultLifetimeMs && IsNear(pointer, sample.Pointer))
            {
                HoverTarget? result = pending.IsCompletedSuccessfully ? pending.Result : null;
                target = result is HoverTarget hit && hit.Bounds.Contains(pointer) ? hit : null;
                expiresAt = sample.StartedAt + ResultLifetimeMs;
            }
            pending = null;
        }

        if (pending is null && foreground != IntPtr.Zero &&
            now >= nextProbe && now - settledAt >= DwellMs)
        {
            nextProbe = now + ProbeIntervalMs;
            sample = (pointer, foreground, generation, now);
            pending = Task.Run(() => HoverProbe.Find(pointer, Environment.ProcessId));
        }

        return target;
    }

    public void Reset()
    {
        generation++;
        target = null;
        foreground = IntPtr.Zero;
        nextProbe = 0;
    }

    private static bool IsNear(Point first, Point second) =>
        Math.Abs(first.X - second.X) <= 3 && Math.Abs(first.Y - second.Y) <= 3;

    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();
}

internal static class HoverProbe
{
    public static HoverTarget? Find(Point pointer, int excludedProcessId)
    {
        try
        {
            var cache = new CacheRequest { AutomationElementMode = AutomationElementMode.None };
            cache.Add(AutomationElement.ProcessIdProperty);
            cache.Add(AutomationElement.IsPasswordProperty);
            cache.Add(AutomationElement.IsOffscreenProperty);
            cache.Add(AutomationElement.ControlTypeProperty);
            cache.Add(AutomationElement.BoundingRectangleProperty);

            using (cache.Activate())
            {
                var element = AutomationElement.FromPoint(new System.Windows.Point(pointer.X, pointer.Y));
                if (element is null) return null;

                var data = element.Cached;
                if (data.ProcessId <= 0 || data.ProcessId == excludedProcessId ||
                    data.IsPassword || data.IsOffscreen)
                {
                    return null;
                }

                string? label = Classify(data.ControlType);
                var area = data.BoundingRectangle;
                if (label is null || area.IsEmpty || !double.IsFinite(area.X) ||
                    !double.IsFinite(area.Y) || !double.IsFinite(area.Width) ||
                    !double.IsFinite(area.Height) || area.Width is < 8 or > 700 ||
                    area.Height is < 8 or > 240 ||
                    !area.Contains(new System.Windows.Point(pointer.X, pointer.Y)))
                {
                    return null;
                }

                var bounds = Rectangle.FromLTRB(
                    (int)Math.Floor(area.Left), (int)Math.Floor(area.Top),
                    (int)Math.Ceiling(area.Right), (int)Math.Ceiling(area.Bottom));
                return bounds.Contains(pointer) ? new HoverTarget(bounds, label) : null;
            }
        }
        catch (Exception error) when (error is ElementNotAvailableException
            or COMException or InvalidOperationException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    private static string? Classify(ControlType type)
    {
        if (type == ControlType.Hyperlink) return "URL";
        if (type == ControlType.Text) return "TXT";
        if (type == ControlType.Image) return "IMG";
        if (type == ControlType.Button || type == ControlType.MenuItem ||
            type == ControlType.CheckBox || type == ControlType.RadioButton ||
            type == ControlType.TabItem || type == ControlType.ComboBox)
        {
            return "UI";
        }

        return null;
    }

    public static void CheckFixture()
    {
        using var fixture = new Form
        {
            Text = "Aurelia UI Automation smoke check",
            StartPosition = FormStartPosition.CenterScreen,
            ClientSize = new Size(300, 100),
            ShowInTaskbar = false,
            TopMost = true
        };
        using var button = new Button
        {
            Text = "Synthetic appointment",
            Bounds = new Rectangle(30, 25, 220, 40)
        };
        fixture.Controls.Add(button);

        Exception? failure = null;
        fixture.Shown += async (_, _) =>
        {
            try
            {
                Point center = button.PointToScreen(new Point(button.Width / 2, button.Height / 2));
                HoverTarget? found = await Task.Run(() => Find(center, 0))
                    .WaitAsync(TimeSpan.FromSeconds(5));
                if (found is not HoverTarget hit || hit.Label != "UI" || !hit.Bounds.Contains(center))
                    throw new InvalidOperationException("UI Automation did not resolve the synthetic button.");

                HoverTarget? excluded = await Task.Run(() => Find(center, Environment.ProcessId))
                    .WaitAsync(TimeSpan.FromSeconds(5));
                if (excluded is not null)
                    throw new InvalidOperationException("Aurelia's own process was included in the hover probe.");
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
        if (failure is not null) throw new InvalidOperationException("Semantic hover smoke check failed.", failure);
        Console.WriteLine("PASS: UI Automation resolved the synthetic button and excluded the HUD process.");
    }
}