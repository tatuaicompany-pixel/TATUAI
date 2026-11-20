<#
    TATU'AI LENS NEXT - cria o atalho "LENS_NEXT_OCR" na Area de Trabalho (script auxiliar, fora dos componentes
    criticos; documentado em docs\engineering\setup.md).

    O atalho nao aponta para um arquivo Python: ele chama wscript.exe com launcher\lens-next.vbs, que executa
    launcher\Start-LensNext.ps1 sem janela de terminal. O Start-LensNext.ps1 entra na raiz do projeto, valida o
    runtime oficial (Python 3.12.10 de %USERPROFILE%\.tatuai\lens-next\venv), roda o check, confere os pesos,
    sobe o backend (pythonw.exe), espera /api/v1/health e abre a interface no navegador.

    Seguranca: nunca duplica e nunca substitui um LENS_NEXT_OCR.lnk que aponte para outro destino (use -Force
    so depois de conferir). Outros atalhos (LENS_NEXT, LENS OCR) nao sao tocados.

    Uso:  powershell -NoProfile -ExecutionPolicy Bypass -File launcher\criar-atalho-lens-next-ocr.ps1
#>
[CmdletBinding()]
param([switch]$Force)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Vbs = Join-Path $PSScriptRoot 'lens-next.vbs'
$Icon = Join-Path $PSScriptRoot 'lens-next-ocr.ico'
$WScript = Join-Path $env:WINDIR 'System32\wscript.exe'
$Desktop = [Environment]::GetFolderPath('Desktop')
$LinkPath = Join-Path $Desktop 'LENS_NEXT_OCR.lnk'
$ExpectedArgs = '"' + $Vbs + '"'

foreach ($required in @($Vbs, (Join-Path $PSScriptRoot 'Start-LensNext.ps1'), $WScript)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "arquivo necessario ausente: $required" }
}

$shell = New-Object -ComObject WScript.Shell
$public = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'LENS_NEXT_OCR.lnk'
if (Test-Path -LiteralPath $public) {
    throw "ja existe um LENS_NEXT_OCR.lnk na Area de Trabalho publica ($public); confira antes de criar outro"
}
if (Test-Path -LiteralPath $LinkPath) {
    $current = $shell.CreateShortcut($LinkPath)
    $same = ($current.TargetPath -ieq $WScript) -and ($current.Arguments -ieq $ExpectedArgs)
    if (-not $same -and -not $Force) {
        throw ("LENS_NEXT_OCR.lnk ja existe e aponta para outro destino: {0} {1}. Nada foi alterado; use -Force " +
               "somente depois de conferir.") -f $current.TargetPath, $current.Arguments
    }
    Write-Host 'Atalho existente com o mesmo destino: sera atualizado no lugar (sem duplicar).'
}

$link = $shell.CreateShortcut($LinkPath)
$link.TargetPath = $WScript
$link.Arguments = $ExpectedArgs
$link.WorkingDirectory = $ProjectRoot
$link.Description = "TATU'AI LENS NEXT OCR - inicializador oficial (Python 3.12.10 do venv oficial)"
$link.WindowStyle = 1
if (Test-Path -LiteralPath $Icon) { $link.IconLocation = "$Icon,0" }
$link.Save()

$saved = $shell.CreateShortcut($LinkPath)
Write-Host "Atalho: $LinkPath"
Write-Host "Destino: $($saved.TargetPath) $($saved.Arguments)"
Write-Host "Iniciar em: $($saved.WorkingDirectory)"
Write-Host "Icone: $($saved.IconLocation)"
