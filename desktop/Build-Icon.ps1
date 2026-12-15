param([Parameter(Mandatory)][string]$OutputPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName WindowsBase,PresentationCore
$xml = [xml](Get-Content (Join-Path $PSScriptRoot '../frontend/public/mark.svg') -Raw)
$gradient = $xml.svg.defs.linearGradient
$brush = [Windows.Media.LinearGradientBrush]::new()
$brush.MappingMode = 'Absolute'
$brush.StartPoint = [Windows.Point]::new($gradient.x1, $gradient.y1)
$brush.EndPoint = [Windows.Point]::new($gradient.x2, $gradient.y2)
foreach ($stop in $gradient.stop) {
    $color = [Windows.Media.ColorConverter]::ConvertFromString($stop.'stop-color')
    $brush.GradientStops.Add([Windows.Media.GradientStop]::new($color, [double]$stop.offset))
}
$sizes = @(16,20,24,32,40,48,64,96,128,256)
$images = foreach ($size in $sizes) {
    $visual = [Windows.Media.DrawingVisual]::new()
    $draw = $visual.RenderOpen()
    $draw.PushTransform([Windows.Media.ScaleTransform]::new($size / 44, $size / 44))
    $radius = $xml.svg.rect.rx
    $draw.DrawRoundedRectangle($brush, $null, [Windows.Rect]::new(0, 0, 44, 44), $radius, $radius)
    foreach ($path in $xml.svg.path) {
        $color = [Windows.Media.ColorConverter]::ConvertFromString($path.fill)
        $fill = [Windows.Media.SolidColorBrush]::new($color)
        $draw.DrawGeometry($fill, $null, [Windows.Media.Geometry]::Parse($path.d))
    }
    $draw.Pop()
    $draw.Close()
    $bitmap = [Windows.Media.Imaging.RenderTargetBitmap]::new(
        $size, $size, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
    $bitmap.Render($visual)
    $encoder = [Windows.Media.Imaging.PngBitmapEncoder]::new()
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $buffer = [IO.MemoryStream]::new()
    $encoder.Save($buffer)
    ,$buffer.ToArray()
    $buffer.Dispose()
}
$writer = [IO.BinaryWriter]::new([IO.File]::Create($OutputPath))
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$sizes.Length)
    $offset = 6 + 16 * $sizes.Length
    for ($i = 0; $i -lt $sizes.Length; $i++) {
        $writer.Write([byte]($sizes[$i] % 256))
        $writer.Write([byte]($sizes[$i] % 256))
        $writer.Write([uint16]0)
        $writer.Write([uint16]1)
        $writer.Write([uint16]32)
        $writer.Write([uint32]$images[$i].Length)
        $writer.Write([uint32]$offset)
        $offset += $images[$i].Length
    }
    foreach ($image in $images) { $writer.Write([byte[]]$image) }
} finally { $writer.Dispose() }
