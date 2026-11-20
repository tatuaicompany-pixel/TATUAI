<#
.SYNOPSIS
  Gera o zip do executável para o GitHub Releases: TatuaiOCR-<versão>-windows-x64.zip (+ .sha256).

  Leva a pasta dist\TatuaiOCR inteira (programa, Python embutido, modelos) MENOS a pasta data (capturas,
  histórico e log de quem usou o programa nesta máquina). A versão vem do primeiro "## x.y.z" do CHANGELOG.md.
#>
param(
    [string]$Dist = "",
    [string]$Saida = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

if (-not $Dist) {
    $candidates = @((Join-Path $env:USERPROFILE "tatuai-build\dist\TatuaiOCR"))
    $dir = Split-Path -Parent $root
    while ($dir) {
        $candidates += (Join-Path $dir "tatuai-build\dist\TatuaiOCR")
        $parent = Split-Path -Parent $dir
        if (-not $parent -or $parent -eq $dir) { break }
        $dir = $parent
    }
    $Dist = $candidates | Where-Object { Test-Path (Join-Path $_ "TatuaiOCR.exe") } | Select-Object -First 1
}
if (-not $Dist -or -not (Test-Path (Join-Path $Dist "TatuaiOCR.exe"))) { throw "TatuaiOCR.exe não encontrado. Rode build-exe.ps1 antes (ou passe -Dist)." }

$version = (Select-String -Path (Join-Path $root "CHANGELOG.md") -Pattern "^## (\d+\.\d+\.\d+)" | Select-Object -First 1).Matches[0].Groups[1].Value
if (-not $Saida) { $Saida = Join-Path (Split-Path -Parent (Split-Path -Parent $Dist)) "release" }
New-Item -ItemType Directory -Force $Saida | Out-Null
$zip = Join-Path $Saida "TatuaiOCR-$version-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }

Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$dataDir = (Join-Path $Dist "data") + "\"
$files = Get-ChildItem $Dist -Recurse -File -Force | Where-Object { -not $_.FullName.StartsWith($dataDir, [StringComparison]::OrdinalIgnoreCase) }
Write-Host "Compactando $($files.Count) arquivos de $Dist (sem a pasta data)..."
$archive = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($f in $files) {
        $rel = "TatuaiOCR/" + $f.FullName.Substring($Dist.TrimEnd("\").Length + 1).Replace("\", "/")
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $f.FullName, $rel, [IO.Compression.CompressionLevel]::Optimal)
    }
} finally { $archive.Dispose() }

$size = (Get-Item $zip).Length
if ($size -ge 2GB) { Write-Warning "O zip passou de 2 GB: o GitHub Releases não aceita arquivos desse tamanho." }
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
"$hash  $(Split-Path -Leaf $zip)" | Set-Content -Path "$zip.sha256" -Encoding ascii
Write-Host ("Release: {0} ({1:N0} MB)" -f $zip, ($size / 1MB))
Write-Host "SHA256: $hash"
