param([string]$Comparison,[string]$ImagePath)
Add-Type -AssemblyName System.Windows.Forms.DataVisualization
Add-Type -AssemblyName System.Drawing
$r=Get-Content -LiteralPath $Comparison -Encoding UTF8 -Raw | ConvertFrom-Json
$c=New-Object System.Windows.Forms.DataVisualization.Charting.Chart
$c.Width=1080
$c.Height=530
$c.BackColor='White'
$c.AntiAliasing='All'
$c.TextAntiAliasingQuality='High'
$title=$c.Titles.Add('同一进程十局回营后的私有字节变化')
$title.Font=New-Object System.Drawing.Font('Microsoft YaHei',18,[Drawing.FontStyle]::Bold)
$title.ForeColor='#213346'
$legend=$c.Legends.Add('curves')
$legend.Docking='Top'
$legend.Alignment='Center'
$legend.Font=New-Object System.Drawing.Font('Microsoft YaHei',10)
$area=$c.ChartAreas.Add('memory')
$area.BackColor='White'
$area.AxisX.Title='第几次自然结算并回营'
$area.AxisY.Title='相对本组第1次回营的变化（MiB）'
foreach($axis in @($area.AxisX,$area.AxisY)){
  $axis.TitleFont=New-Object System.Drawing.Font('Microsoft YaHei',10)
  $axis.LabelStyle.Font=New-Object System.Drawing.Font('Microsoft YaHei',9)
  $axis.LineColor='#9CAABD'
  $axis.MajorTickMark.LineColor='#9CAABD'
}
$area.AxisX.Minimum=1
$area.AxisX.Maximum=10
$area.AxisX.Interval=1
$area.AxisX.MajorGrid.Enabled=$false
$area.AxisY.MajorGrid.LineColor='#E4EAF0'
$area.AxisY.MajorGrid.LineDashStyle='Solid'
$tail=New-Object System.Windows.Forms.DataVisualization.Charting.StripLine
$tail.IntervalOffset=6
$tail.StripWidth=4
$tail.BackColor='#F1F5F8'
[void]$area.AxisX.StripLines.Add($tail)
foreach($setup in @(@('baseline','基线','#587795'),@('candidate','普通怪复用','#AB5629'))){
  $s=$c.Series.Add($setup[1])
  $s.ChartArea='memory'
  $s.Legend='curves'
  $s.ChartType='Line'
  $s.BorderWidth=3
  if ($setup[0] -eq 'baseline') { $s.BorderDashStyle='Dash' }
  $s.MarkerStyle='Circle'
  $s.MarkerSize=7
  $s.Color=$setup[2]
  $base=$r.rounds[0].($setup[0]).private_MiB
  foreach($row in $r.rounds){
    [void]$s.Points.AddXY([double]$row.round,[double]($row.($setup[0]).private_MiB-$base))
  }
}
$c.SaveImage($ImagePath,[System.Windows.Forms.DataVisualization.Charting.ChartImageFormat]::Png)
$c.Dispose()
