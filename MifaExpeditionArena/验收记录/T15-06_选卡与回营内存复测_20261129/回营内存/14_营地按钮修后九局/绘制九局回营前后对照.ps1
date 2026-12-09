param(
    [string]$InputCsv = (Join-Path $PSScriptRoot '原九局与修后九局逐营对比.csv'),
    [string]$OutputPng = (Join-Path $PSScriptRoot '原速九局回营内存对照.png')
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms.DataVisualization
Add-Type -AssemblyName System.Drawing
$rows = @(Import-Csv -LiteralPath $InputCsv -Encoding UTF8)
if ($rows.Count -ne 10 -or ($rows.cycle -join ',') -ne '0,1,2,3,4,5,6,7,8,9') { throw 'Expected baseline and nine camps' }
foreach ($row in $rows) {
    if ([int]$row.before_tail_samples -lt 2 -or [int]$row.after_tail_samples -lt 2) { throw 'Incomplete four-second median' }
}
function Color([string]$hex) { return [Drawing.ColorTranslator]::FromHtml($hex) }
function Font([int]$size, [Drawing.FontStyle]$style = 'Regular') {
    return [Drawing.Font]::new('Microsoft YaHei UI', $size, $style, [Drawing.GraphicsUnit]::Pixel)
}
$chart = [Windows.Forms.DataVisualization.Charting.Chart]::new()
$chart.Width = 1680
$chart.Height = 744
$chart.BackColor = [Drawing.Color]::White
$chart.AntiAliasing = 'All'
$chart.TextAntiAliasingQuality = 'High'
function Position($x,$y,$w,$h) { return [Windows.Forms.DataVisualization.Charting.ElementPosition]::new($x,$y,$w,$h) }
function Add-Text($body,$x,$y,$w,$h,$size,$ink,$style='Regular') {
    $title = [Windows.Forms.DataVisualization.Charting.Title]::new()
    $title.Text = $body
    $title.Position = Position $x $y $w $h
    $title.Alignment = 'MiddleLeft'
    $title.Font = Font $size $style
    $title.ForeColor = Color $ink
    [void]$chart.Titles.Add($title)
}
Add-Text '九次回营后的进程私有内存' 3.7 2.0 69 9 38 '#18313B' 'Bold'
Add-Text '单人、种子 150628、1 倍速。每次回营静置十秒，取末四秒的 Windows 读数中位数。' 3.7 11.9 92 6 22 '#4E6167'
$sections = @(
    @{Name='camp'; Start=1; Left=3; Width=54; Header='每次回营的私有内存（MiB）'},
    @{Name='tail'; Start=6; Left=60; Width=37; Header='相对第六营的变化（MiB）'}
)
foreach ($section in $sections) {
    Add-Text $section.Header ($section.Left+0.7) 21 $section.Width 5.8 23 '#18313B' 'Bold'
    $area = [Windows.Forms.DataVisualization.Charting.ChartArea]::new($section.Name)
    $area.Position = Position $section.Left 28 $section.Width 64
    $area.BackColor = [Drawing.Color]::White
    $area.AxisX.Minimum = $section.Start - 0.25
    $area.AxisX.Maximum = 9.25
    $area.AxisX.Interval = 1
    $area.AxisX.LabelStyle.IntervalOffset = 0.25
    $area.AxisX.LabelStyle.Format = '0'
    $area.AxisX.MajorGrid.Enabled = $false
    $area.AxisX.Title = '回营次数'
    $area.AxisX.TitleFont = Font 20
    $area.AxisX.TitleForeColor = Color '#485960'
    $area.AxisY.IsStartedFromZero = $false
    $area.AxisY.MajorGrid.LineColor = Color '#D8E2E2'
    $area.AxisY.MajorGrid.LineWidth = 1
    foreach($axis in @($area.AxisX,$area.AxisY)) {
        $axis.LabelStyle.Font = Font 18
        $axis.LabelStyle.ForeColor = Color '#52616A'
        $axis.MajorTickMark.Enabled = $false
        $axis.LineWidth = 0
        $axis.IsLabelAutoFit = $false
    }
    [void]$chart.ChartAreas.Add($area)
    $values = @()
    foreach ($arm in @('before','after')) {
        $field = $arm + '_private_MiB'
        $series = [Windows.Forms.DataVisualization.Charting.Series]::new($section.Name+'_'+$arm)
        $series.ChartType = 'Line'
        $series.ChartArea = $section.Name
        $series.IsVisibleInLegend = $false
        $series.BorderWidth = 4
        $series.MarkerStyle = 'Circle'
        $series.MarkerSize = 10
        $series.Color = if ($arm -eq 'before') {Color '#687788'} else {Color '#097C70'}
        foreach ($i in $section.Start..9) {
            $y = [double]$rows[$i].$field
            if ($section.Name -eq 'tail') { $y -= [double]$rows[6].$field }
            $values += $y
            [void]$series.Points.AddXY([double]$i, $y)
        }
        [void]$chart.Series.Add($series)
    }
    $extent = $values | Measure-Object -Minimum -Maximum
    $span = [math]::Max(1,$extent.Maximum-$extent.Minimum)
    $scale = [math]::Pow(10,[math]::Floor([math]::Log10($span/4)))
    $unit = @(.5,1,2,5,10) | Where-Object { $_*$scale -ge $span/5 } | Select-Object -First 1
    $step = $unit*$scale
    $area.AxisY.Minimum = [math]::Floor(($extent.Minimum-$span*.04)/$step)*$step
    $area.AxisY.Maximum = [math]::Ceiling(($extent.Maximum+$span*.04)/$step)*$step
    $area.AxisY.Interval = $step
    $area.AxisY.LabelStyle.Format = if ($section.Name -eq 'tail') { '+0.##;-0.##;0' } else { '0.##' }
}
Add-Text '●  修前' 80 4.6 8 5 21 '#687788' 'Bold'
Add-Text '●  修后' 89 4.6 8 5 21 '#097C70' 'Bold'
try {
    $chart.SaveImage($OutputPng, [Windows.Forms.DataVisualization.Charting.ChartImageFormat]::Png)
} finally {
    $chart.Dispose()
}
