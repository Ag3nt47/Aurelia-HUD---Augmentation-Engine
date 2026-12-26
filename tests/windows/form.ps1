# A plain Windows app with one of everything, for the tests to look at. It says where each thing is.
param([string]$Out)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public class Dpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }'
[Dpi]::SetProcessDPIAware() | Out-Null
$form = New-Object Windows.Forms.Form -Property @{ Text = 'Aurelia test form'; StartPosition = 'Manual'; Left = 60; Top = 60; Width = 640; Height = 460; TopMost = $true }
$things = @{}
function Put($name, $thing, $x, $y, $w, $h, $text) { $thing.SetBounds($x, $y, $w, $h); if ($text) { $thing.Text = $text }; $form.Controls.Add($thing); $script:things[$name] = $thing }
Put 'save' (New-Object Windows.Forms.Button) 20 20 120 36 'Save file'
Put 'off' (New-Object Windows.Forms.Button) 160 20 120 36 'Not now'
$things['off'].Enabled = $false
Put 'check' (New-Object Windows.Forms.CheckBox) 300 24 200 28 'Keep a copy'
$things['check'].Checked = $true
Put 'name' (New-Object Windows.Forms.TextBox) 20 80 260 28 'Boston to Kyoto'
Put 'secret' (New-Object Windows.Forms.TextBox) 300 80 200 28 'hunter2'
$things['secret'].UseSystemPasswordChar = $true
$list = New-Object Windows.Forms.ListBox
'Flights', 'Trains', 'Hotels' | ForEach-Object { [void]$list.Items.Add($_) }
Put 'list' $list 20 130 200 90 $null
Put 'link' (New-Object Windows.Forms.LinkLabel) 300 130 200 24 'Read the manual'
# Painted by hand: no app names what is in it.
$canvas = New-Object Windows.Forms.Panel
$canvas.BackColor = [Drawing.Color]::White
$canvas.Add_Paint({ param($s, $e)
    $e.Graphics.DrawString('Hidden treasure map', (New-Object Drawing.Font 'Segoe UI', 18), [Drawing.Brushes]::Black, 20, 20)
    $e.Graphics.DrawRectangle((New-Object Drawing.Pen ([Drawing.Color]::Black), 3), 330, 40, 110, 70) })
Put 'canvas' $canvas 20 240 580 150 $null
$form.Add_Shown({ $form.Activate(); $all = @{}
    foreach ($name in $things.Keys) { $r = $things[$name].RectangleToScreen($things[$name].ClientRectangle); $all[$name] = @($r.X, $r.Y, $r.Width, $r.Height) }
    $all | ConvertTo-Json | Set-Content -Encoding ascii $Out })
[void]$form.ShowDialog()
