<#
    TATU'AI LENS NEXT - inicializador oficial.

    Acionado pelo atalho "LENS_NEXT" da Area de Trabalho, atraves de launcher\lens-next.vbs
    (que o executa sem janela de terminal).

    O que faz, nesta ordem:
      1. Entra no diretorio do projeto (raiz, nao a Area de Trabalho).
      2. Verifica se ja existe uma instancia ativa; se houver, apenas reabre a interface nela.
      3. Confere o ambiente Python com "python -m lens_next check".
      3b. Confere a integridade (SHA256) dos pesos PP-OCRv5 e baixa somente o que faltar, da revisao fixada
          ("python -m lens_next models install"). Nao bloqueia: sem os pesos, o PP-OCRv6 assume.
      4. Escolhe uma porta livre (preferencia: config/default.toml).
      5. Sobe o backend com pythonw.exe (sem console) e espera /api/v1/health responder.
      6. Abre a interface no navegador padrao.
    Qualquer falha vira uma caixa de mensagem legivel + registro em <runtime>\logs\launcher.log.

    Para encerrar com seguranca: launcher\Stop-LensNext.ps1
#>
[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [int]$Port = 0
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$RuntimeHome = if ($env:LENS_NEXT_HOME) { $env:LENS_NEXT_HOME } else { Join-Path $env:USERPROFILE '.tatuai\lens-next' }
$RunFile = Join-Path $RuntimeHome 'run\server.json'
$LogDir  = Join-Path $RuntimeHome 'logs'
$LogFile = Join-Path $LogDir 'launcher.log'
# Runtime oficial (docs/engineering/python-runtime.md): Python 3.12.10 deste venv, fixo. LENS_NEXT_HOME muda so a
# pasta de dados; nunca o interpretador. Nenhum outro Python (3.14 global, venv temporario, .venv da raiz) e aceito.
$VenvDir = Join-Path $env:USERPROFILE '.tatuai\lens-next\venv'
$OfficialVersion = '3.12.10'
$PyW     = Join-Path $VenvDir 'Scripts\pythonw.exe'
$Py      = Join-Path $VenvDir 'Scripts\python.exe'

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-Log {
    param([string]$Message)
    $line = '{0}  {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    try { Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8 } catch { }
    try { Add-Content -LiteralPath (Join-Path $PSScriptRoot 'ultima-execucao.log') -Value $line -Encoding UTF8 } catch { }
}

function Show-Problem {
    param([string]$Title, [string]$Message)
    Write-Log ("ERRO [{0}] {1}" -f $Title, ($Message -replace '\r?\n', ' | '))
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $full = $Message + "`r`n`r`nRegistro completo:`r`n" + $LogFile
        [System.Windows.Forms.MessageBox]::Show($full, "LENS NEXT - $Title",
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Error) | Out-Null
    } catch {
        Write-Log "nao foi possivel exibir a caixa de mensagem: $($_.Exception.Message)"
    }
}

function Test-Health {
    param([int]$HealthPort)
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$HealthPort/api/v1/health" -TimeoutSec 3 -Method Get
        if ($r.app -eq 'lens-next') { return $r }
    } catch { }
    return $null
}

function Get-RunningInstance {
    if (-not (Test-Path -LiteralPath $RunFile)) { return $null }
    try {
        $info = Get-Content -LiteralPath $RunFile -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Write-Log 'run\server.json ilegivel; sera descartado'
        Remove-Item -LiteralPath $RunFile -Force -ErrorAction SilentlyContinue
        return $null
    }
    if (-not $info.port) { return $null }
    $health = Test-Health -HealthPort ([int]$info.port)
    if ($health) {
        # So reaproveita instancia iniciada pelo venv do proprio LENS NEXT. Outra copia do projeto (ex.: worktree de
        # outro agente) ou outro Python (ex.: 3.14 do sistema) gravando no mesmo run\server.json nao e reaproveitada:
        # esta instancia sobe numa porta livre e passa a ser a registrada.
        $exe = [string]$info.executable
        if ($exe -and -not $exe.StartsWith($VenvDir, [System.StringComparison]::OrdinalIgnoreCase)) {
            Write-Log ("instancia de outro ambiente na porta {0} ({1}); nao sera reaproveitada" -f $info.port, $exe)
            return $null
        }
        return [pscustomobject]@{ Port = [int]$info.port; Health = $health }
    }
    Write-Log ("instancia registrada na porta {0} nao respondeu; registro obsoleto removido" -f $info.port)
    Remove-Item -LiteralPath $RunFile -Force -ErrorAction SilentlyContinue
    return $null
}

function Test-OfficialInterpreter {
    # Valida sys.executable, sys.version, sys.prefix, sys.base_prefix e o site-packages efetivo antes de qualquer uso.
    # Sem aspas duplas: o PowerShell 5.1 as remove ao repassar argumentos a executaveis nativos.
    $probe = "import json, sys, sysconfig; print(json.dumps({'executable': sys.executable, 'version': sys.version.split()[0], 'prefix': sys.prefix, 'base_prefix': sys.base_prefix, 'purelib': sysconfig.get_paths()['purelib']}))"
    try {
        $raw = & $Py -X utf8 -I -c $probe 2>&1 | Out-String
        $info = $raw | ConvertFrom-Json
    } catch {
        return "nao foi possivel consultar o interpretador $Py : $raw"
    }
    Write-Log ("interpretador: {0} | versao {1} | prefix {2} | base {3} | site-packages {4}" -f $info.executable, $info.version, $info.prefix, $info.base_prefix, $info.purelib)
    $venvFull = [System.IO.Path]::GetFullPath($VenvDir).TrimEnd('\')
    $problems = @()
    if ($info.version -ne $OfficialVersion) { $problems += "versao $($info.version) (exigida $OfficialVersion)" }
    if ($info.prefix -eq $info.base_prefix) { $problems += 'o interpretador nao esta num ambiente virtual' }
    elseif (-not [string]::Equals(([string]$info.prefix).TrimEnd('\'), $venvFull, [System.StringComparison]::OrdinalIgnoreCase)) { $problems += "ambiente virtual nao oficial: $($info.prefix)" }
    if (-not ([string]$info.purelib).StartsWith($venvFull, [System.StringComparison]::OrdinalIgnoreCase)) { $problems += "site-packages fora do venv oficial: $($info.purelib)" }
    if ($problems.Count -gt 0) { return ($problems -join '; ') }
    return $null
}

function Test-PortFree {
    param([int]$Candidate)
    try {
        $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Candidate)
        $listener.Start(); $listener.Stop()
        return $true
    } catch { return $false }
}

function Get-PreferredPort {
    $configFile = Join-Path $ProjectRoot 'config\default.toml'
    if (Test-Path -LiteralPath $configFile) {
        $match = Select-String -LiteralPath $configFile -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -First 1
        if ($match) { return [int]$match.Matches[0].Groups[1].Value }
    }
    return 8765
}

function Get-FreePort {
    param([int]$Preferred)
    if ($Preferred -gt 0 -and (Test-PortFree $Preferred)) { return $Preferred }
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $free = $listener.LocalEndpoint.Port
    $listener.Stop()
    Write-Log "porta $Preferred ocupada; usando $free"
    return $free
}

function Open-Interface {
    param([int]$UiPort)
    if ($NoBrowser) { return }
    Start-Process "http://127.0.0.1:$UiPort/" | Out-Null
}

try {
    Write-Log '================ inicio ================'
    if (-not (Test-Path -LiteralPath $ProjectRoot)) { throw "pasta do projeto inexistente: $ProjectRoot" }

    # (2) diretorio de trabalho correto: a raiz do projeto
    Set-Location -LiteralPath $ProjectRoot
    Write-Log "projeto: $ProjectRoot"
    $env:PYTHONPATH = Join-Path $ProjectRoot 'src'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONNOUSERSITE = '1'   # nunca misturar o site-packages do usuario (AppData\Roaming\Python)

    # (4) instancia unica: reaproveita a que ja estiver no ar
    $running = Get-RunningInstance
    if ($running) {
        Write-Log ("instancia ativa na porta {0} (status {1}); reabrindo a interface" -f $running.Port, $running.Health.status)
        Open-Interface -UiPort $running.Port
        exit 0
    }

    # (5) ambiente Python
    if (-not (Test-Path -LiteralPath $Py)) {
        Show-Problem 'Ambiente nao encontrado' @"
O ambiente Python do LENS NEXT nao foi encontrado em:
$VenvDir

Para criar o ambiente, abra o PowerShell na pasta do projeto e execute:
  py -3.12 -m venv "$VenvDir"
  & "$Py" -m pip install -r requirements.lock.txt
"@
        exit 1
    }

    $interpreterProblem = Test-OfficialInterpreter
    if ($interpreterProblem) {
        Show-Problem 'Runtime Python incorreto' @"
O LENS NEXT so executa com o Python $OfficialVersion do ambiente oficial:
$Py

Problema: $interpreterProblem

Veja docs\engineering\python-runtime.md. Nao use o Python global nem crie outro ambiente.
"@
        exit 1
    }

    $checkOut = Join-Path $LogDir 'check.out'
    $checkErr = Join-Path $LogDir 'check.err'
    $check = Start-Process -FilePath $Py -ArgumentList @('-X', 'utf8', '-m', 'lens_next', 'check') `
        -WorkingDirectory $ProjectRoot -WindowStyle Hidden -Wait -PassThru `
        -RedirectStandardOutput $checkOut -RedirectStandardError $checkErr
    $checkText = if (Test-Path -LiteralPath $checkOut) { (Get-Content -LiteralPath $checkOut -Raw) } else { '' }
    Write-Log "check (codigo $($check.ExitCode)): $($checkText.Trim())"
    if ($check.ExitCode -ne 0) {
        $problems = ''
        try { $problems = (($checkText | ConvertFrom-Json).problems) -join "`r`n  - " } catch { }
        if (-not $problems) {
            $problems = (Get-Content -LiteralPath $checkErr -Raw -ErrorAction SilentlyContinue)
        }
        Show-Problem 'Ambiente incompleto' @"
O LENS NEXT nao pode iniciar porque o ambiente esta incompleto:

  - $problems

Reinstale as dependencias com:
  & "$Py" -m pip install -r "$ProjectRoot\requirements.lock.txt"
"@
        exit 1
    }

    # (3b) pesos PP-OCRv5: verifica SHA256 e baixa so o que faltar (somente pesos; nenhum documento sai da maquina)
    $modelsOut = Join-Path $LogDir 'models.out'
    $modelsErr = Join-Path $LogDir 'models.err'
    $models = Start-Process -FilePath $Py -ArgumentList @('-X', 'utf8', '-m', 'lens_next', 'models', 'install') `
        -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $modelsOut -RedirectStandardError $modelsErr
    $null = $models.Handle  # garante ExitCode disponivel apos WaitForExit
    if (-not $models.WaitForExit(300000)) {
        try { $models.Kill() } catch { }
        Write-Log 'models install excedeu 300 s e foi interrompido; o motor PP-OCRv6 assume se faltarem pesos'
    } else {
        $modelsText = if (Test-Path -LiteralPath $modelsOut) { (Get-Content -LiteralPath $modelsOut -Raw) } else { '' }
        $modelsLast = ($modelsText -split "`r?`n" | Where-Object { $_ } | Select-Object -Last 1)
        $modelsOk = $false
        try { $modelsOk = [bool](($modelsLast | ConvertFrom-Json).ok) } catch { }
        if ($modelsOk) {
            Write-Log 'pesos PP-OCRv5 integros (SHA256 conferido)'
        } else {
            Write-Log ("atencao: pesos PP-OCRv5 incompletos (codigo {0}); o motor PP-OCRv6 assume. Detalhe: {1}" -f `
                $models.ExitCode, ($modelsText -replace '\r?\n', ' | '))
        }
    }

    # (1) backend
    $chosenPort = if ($Port -gt 0) { Get-FreePort -Preferred $Port } else { Get-FreePort -Preferred (Get-PreferredPort) }
    $exe = if (Test-Path -LiteralPath $PyW) { $PyW } else { $Py }
    Write-Log "subindo o servidor em 127.0.0.1:$chosenPort com $exe"
    $server = Start-Process -FilePath $exe -ArgumentList @('-X', 'utf8', '-m', 'lens_next', 'serve', '--port', "$chosenPort") `
        -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru

    $deadline = (Get-Date).AddSeconds(90)
    $health = $null
    while ((Get-Date) -lt $deadline) {
        if ($server.HasExited) { break }
        $health = Test-Health -HealthPort $chosenPort
        if ($health) { break }
        Start-Sleep -Milliseconds 400
    }

    if (-not $health) {
        $tail = ''
        $stderrLog = Join-Path $LogDir 'stderr.log'
        foreach ($candidate in @($stderrLog, (Join-Path $LogDir 'lens-next.log'))) {
            if (Test-Path -LiteralPath $candidate) {
                $tail = (Get-Content -LiteralPath $candidate -Tail 15 -ErrorAction SilentlyContinue) -join "`r`n"
                if ($tail) { break }
            }
        }
        if ($server.HasExited) {
            Show-Problem 'O servidor encerrou ao iniciar' @"
O backend do LENS NEXT terminou sozinho (codigo $($server.ExitCode)) antes de ficar pronto.

Ultimas mensagens:
$tail
"@
        } else {
            try { $server.Kill() } catch { }
            Show-Problem 'O servidor nao respondeu' @"
O backend nao respondeu em http://127.0.0.1:$chosenPort apos 90 segundos e foi encerrado.

Ultimas mensagens:
$tail
"@
        }
        exit 1
    }

    Write-Log ("pronto: porta {0}, status {1}, instancia {2}" -f $chosenPort, $health.status, $health.instance_id)
    if ($health.status -ne 'ok') {
        Write-Log ("atencao: verificacoes degradadas -> {0}" -f ($health.checks | ConvertTo-Json -Compress))
    }

    # (interface)
    Open-Interface -UiPort $chosenPort
    exit 0
}
catch {
    Show-Problem 'Falha inesperada' $_.Exception.Message
    exit 1
}
