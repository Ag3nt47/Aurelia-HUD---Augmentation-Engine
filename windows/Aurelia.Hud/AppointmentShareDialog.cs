using System.Drawing;
using System.Globalization;
using System.Text;
using System.Windows.Forms;

internal sealed class AppointmentShareDialog : Form
{
    public AppointmentShareDialog(AppointmentShareContent content)
    {
        Text = "Share appointment with Consilium?";
        AutoScaleMode = AutoScaleMode.Font;
        ClientSize = new Size(540, 310);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterScreen;
        MaximizeBox = false;
        MinimizeBox = false;

        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            Padding = new Padding(16),
            ColumnCount = 2,
            RowCount = 5
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 50));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 50));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));

        var description = new Label
        {
            Text = "Consilium will receive these appointment details to prepare Calendar, Map, and Contact cards.",
            AutoSize = true,
            MaximumSize = new Size(480, 0),
            Margin = new Padding(0, 0, 0, 12)
        };
        layout.Controls.Add(description, 0, 0);
        layout.SetColumnSpan(description, 2);

        AddField(layout, 1, "Person", DisplayValue(content.Person), multiline: true);
        AddField(layout, 2, "Place", DisplayValue(content.Place), multiline: true);
        AddField(layout, 3, "Start with UTC offset", content.StartsAt.Replace('T', ' '), multiline: false);

        var cancel = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel, AutoSize = true };
        var share = new Button { Text = "Share once", DialogResult = DialogResult.OK, AutoSize = true };
        var buttons = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            AutoSize = true,
            FlowDirection = FlowDirection.RightToLeft,
            WrapContents = false,
            Margin = new Padding(0, 8, 0, 0)
        };
        buttons.Controls.Add(share);
        buttons.Controls.Add(cancel);
        layout.Controls.Add(buttons, 0, 4);
        layout.SetColumnSpan(buttons, 2);

        Controls.Add(layout);
        AcceptButton = cancel;
        CancelButton = cancel;
        ActiveControl = cancel;
    }

    private static void AddField(TableLayoutPanel layout, int row, string label, string value, bool multiline)
    {
        layout.Controls.Add(new Label
        {
            Text = label,
            AutoSize = true,
            Margin = new Padding(0, 7, 12, 0)
        }, 0, row);
        layout.Controls.Add(new TextBox
        {
            AccessibleName = label,
            Text = value,
            ReadOnly = true,
            Multiline = multiline,
            ScrollBars = multiline ? ScrollBars.Vertical : ScrollBars.None,
            Dock = multiline ? DockStyle.Fill : DockStyle.Top
        }, 1, row);
    }

    private static string DisplayValue(string value)
    {
        var display = new StringBuilder(value.Length);
        foreach (Rune rune in value.EnumerateRunes())
        {
            if (rune.Value == '\\')
                display.Append("\\\\");
            else if (Rune.GetUnicodeCategory(rune) is UnicodeCategory.Control or UnicodeCategory.Format
                     or UnicodeCategory.LineSeparator or UnicodeCategory.ParagraphSeparator)
                display.Append("\\u{").Append(rune.Value.ToString("X4", CultureInfo.InvariantCulture)).Append('}');
            else
                display.Append(rune.ToString());
        }
        return display.ToString();
    }
}
