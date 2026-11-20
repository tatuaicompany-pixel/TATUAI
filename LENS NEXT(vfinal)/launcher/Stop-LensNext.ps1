<#
    TATU'AI LENS NEXT - encerramento seguro.

    Pede o desligamento pela propria API (/api/v1/system/shutdown), que fecha tarefas, banco e
    arquivos abertos. Só recorre a encerrar o processo se ele ignorar o pedido - e apenas o
    processo cujo pid e executavel coincidem com os registrados em run\server.json.
#>
[CmdletBinding()]
param([int]$TimeoutSeconds = 30)

$ErrorActionPreference = 'Stop'

$RuntimeHome = if ($env:LENS_NEXT_HOME) { $env:LENS_NEXT_HOME } else { Join-Path $env:USERPROFILE '.tatuai\lens-next' }
$RunFile = Join-Path $RuntimeHome 'run\server.json'

if (-not (Test-Path -LiteralPath $RunFile)) {
    Write-Host 'LENS NEXT nao esta em execucao (nenhuma instancia registrada).'
    exit 0
}

$info = Get-Content -LiteralPath $RunFile -Raw -Encoding UTF8 | ConvertFrom-Json
$port = [int]$info.port
Write-Host "Encerrando o LENS NEXT (porta $port, pid $($info.pid))..."

try {
    Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/v1/system/shutdown" -Method Post `
        -Headers @{ 'X-Lens-Request' = '1' } -TimeoutSec 5 | Out-Null
} catch {
    Write-Host "A API nao aceitou o pedido ($($_.Exception.Message)); verificando o processo."
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/v1/health" -TimeoutSec 2 -Method Get | Out-Null
    } catch {
        Write-Host 'LENS NEXT encerrado.'
        exit 0
    }
    Start-Sleep -Milliseconds 500
}

# A API nao encerrou a tempo: so entao finalizamos o processo, conferindo identidade.
$proc = Get-Process -Id ([int]$info.pid) -ErrorAction SilentlyContinue
if (-not $proc) {
    Write-Host 'O processo ja nao existe.'
    Remove-Item -LiteralPath $RunFile -Force -ErrorAction SilentlyContinue
    exit 0
}
if ($proc.Path -ne $info.executable) {
    Write-Warning "O pid $($info.pid) agora pertence a outro programa ($($proc.Path)); nada foi encerrado."
    exit 1
}
Write-Host 'O servidor nao respondeu ao pedido; encerrando o processo.'
$proc.Kill()
$proc.WaitForExit(10000) | Out-Null
Remove-Item -LiteralPath $RunFile -Force -ErrorAction SilentlyContinue
Write-Host 'LENS NEXT encerrado.'
exit 0
