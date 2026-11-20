<#
.SYNOPSIS
  Creates the Desktop shortcuts "Tatu_Whisper" (start) and "Tatu_Whisper - Encerrar" (explicit stop),
  with an icon drawn here (PNG-in-ICO, 256 px).
#>
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$ico = Join-Path $here "tatu-whisper.ico"

Add-Type -AssemblyName System.Drawing
$size = 256
$bmp = New-Object System.Drawing.Bitmap $size, $size
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = "AntiAlias"
$g.Clear([System.Drawing.Color]::Transparent)
$rect = New-Object System.Drawing.Rectangle 8, 8, 240, 240
$brush = New-Object System.Drawing.Drawing2D.LinearGradientBrush $rect, ([System.Drawing.Color]::FromArgb(255, 53, 182, 245)), ([System.Drawing.Color]::FromArgb(255, 15, 106, 163)), 60
$g.FillEllipse($brush, $rect)
$pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::White), 18
$pen.StartCap = "Round"; $pen.EndCap = "Round"
$bars = @(@(64, 30), @(98, 58), @(128, 84), @(158, 58), @(192, 30))
foreach ($b in $bars) { $g.DrawLine($pen, $b[0], 128 - $b[1], $b[0], 128 + $b[1]) }
$g.Dispose()
$ms = New-Object System.IO.MemoryStream
$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
$png = $ms.ToArray()
$fs = [System.IO.File]::Create($ico)
$w = New-Object System.IO.BinaryWriter $fs
$w.Write([uint16]0); $w.Write([uint16]1); $w.Write([uint16]1)            # ICONDIR
$w.Write([byte]0); $w.Write([byte]0); $w.Write([byte]0); $w.Write([byte]0) # 256x256, no palette
$w.Write([uint16]1); $w.Write([uint16]32); $w.Write([uint32]$png.Length); $w.Write([uint32]22)
$w.Write($png)
$w.Close()

$desktop = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
foreach ($s in @(@("Tatu_Whisper", "", "Inicia o Tatu_Whisper (legendagem inteligente) no TATU"),
                 @("Tatu_Whisper - Encerrar", " stop", "Encerra os processos iniciados pelo atalho do Tatu_Whisper"))) {
  $lnk = $shell.CreateShortcut((Join-Path $desktop "$($s[0]).lnk"))
  $lnk.TargetPath = Join-Path $env:SystemRoot "System32\wscript.exe"
  $lnk.Arguments = "`"$(Join-Path $here 'tatu-whisper.vbs')`"$($s[1])"
  $lnk.WorkingDirectory = Split-Path -Parent $here
  $lnk.IconLocation = "$ico,0"
  $lnk.Description = $s[2]
  $lnk.Save()
  Write-Output "Atalho criado: $(Join-Path $desktop "$($s[0]).lnk")"
}
