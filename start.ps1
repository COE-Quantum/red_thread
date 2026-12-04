<#
.SYNOPSIS
    Start Red Thread locally: the local LLM (Ollama), the FastAPI backend and the Vite frontend.

.DESCRIPTION
    The first run sets everything up: backend\.venv, frontend\node_modules and the Ollama model.
    Later runs reinstall dependencies only when requirements.txt or package-lock.json change.

    Backend and frontend logs share this window. Press Ctrl+C to stop everything; an Ollama
    server started by this script is stopped too.

    Settings are read from the shell environment first, then from backend\.env (copy
    backend\.env.example), then the defaults. See backend\.env.example for the full list.

.PARAMETER NoLlm
    Do not check or start Ollama. The game loads, but interrogating suspects fails (LLM_UNAVAILABLE).

.PARAMETER NoBrowser
    Do not open the game in the browser.

.PARAMETER BackendPort
    Backend port. Default: API_PORT, or 8000.

.PARAMETER FrontendPort
    Frontend (Vite) port. Default: 5173.

.EXAMPLE
    .\start.ps1

.EXAMPLE
    .\start.ps1 -NoLlm -FrontendPort 5174
#>
[CmdletBinding()]
param(
    [switch]$NoLlm,
    [switch]$NoBrowser,
    [ValidateRange(0, 65535)][int]$BackendPort = 0,
    [ValidateRange(1, 65535)][int]$FrontendPort = 5173
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest's progress bar is slow in Windows PowerShell
$Root = $PSScriptRoot
$BackendDir = Join-Path $Root 'backend'
$FrontendDir = Join-Path $Root 'frontend'
$DefaultModel = 'qwen2.5:7b'

function Write-Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message) { Write-Host "    $Message" -ForegroundColor Green }
function Write-Note([string]$Message) { Write-Host "    $Message" }
function Write-Warn([string]$Message) { Write-Host "    WARNING: $Message" -ForegroundColor Yellow }

# Runs a native command and throws $ErrorMessage if it exits non-zero. Warnings on stderr
# (pip, npm, ollama) are not failures; Windows PowerShell 5.1 would otherwise stop on them.
function Invoke-Native([string]$ErrorMessage, [string]$FilePath, [string[]]$ArgumentList) {
    $ErrorActionPreference = 'Continue'
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) { throw $ErrorMessage }
}

function Get-Setting([string]$Name, [string]$Default) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($value -and $value.Trim()) { return $value.Trim() }
    return $Default
}

# Loads KEY=VALUE lines from a .env file. Variables already set in the shell win.
function Import-DotEnv([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    foreach ($line in Get-Content -LiteralPath $Path) {
        if ($line -notmatch '^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') { continue }
        $name = $Matches[1]
        $raw = $Matches[2]
        if ($raw -match '^"([^"]*)"' -or $raw -match "^'([^']*)'") {
            $value = $Matches[1]
        } else {
            $value = ($raw -replace '\s+#.*$', '').Trim()
        }
        if (-not [Environment]::GetEnvironmentVariable($name)) {
            Set-Item -LiteralPath "Env:$name" -Value $value
        }
    }
    Write-Ok "Loaded settings from $Path"
}

# Returns @{ Exe; Args; Version } for the first Python 3.10+ found, or $null.
function Find-Python {
    $ErrorActionPreference = 'Continue'   # the Microsoft Store "python" stub writes to stderr
    $candidates = @(
        @{ Exe = 'py'; Args = @('-3') },
        @{ Exe = 'python'; Args = @() },
        @{ Exe = 'python3'; Args = @() }
    )
    foreach ($candidate in $candidates) {
        if (-not (Get-Command $candidate.Exe -ErrorAction SilentlyContinue)) { continue }
        $pyArgs = $candidate.Args
        $version = & $candidate.Exe @pyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and "$version" -match '^\d+\.\d+$' -and [version]"$version" -ge [version]'3.10') {
            return @{ Exe = $candidate.Exe; Args = $pyArgs; Version = "$version" }
        }
    }
    return $null
}

# True when the hash recorded in $Stamp matches $Source (dependencies are up to date).
function Test-Stamp([string]$Source, [string]$Stamp) {
    if (-not (Test-Path -LiteralPath $Stamp)) { return $false }
    $expected = (Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash
    return ((Get-Content -LiteralPath $Stamp -Raw).Trim() -eq $expected)
}

function Save-Stamp([string]$Source, [string]$Stamp) {
    (Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash | Set-Content -LiteralPath $Stamp -Encoding ascii
}

function Assert-PortFree([int]$Port, [string]$What) {
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $listener) { return }
    $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
    $ownerText = if ($owner) { "$($owner.ProcessName) (PID $($owner.Id))" } else { "PID $($listener.OwningProcess)" }
    throw "Port $Port, needed for the $What, is already used by $ownerText. Stop it, or pick another port (-BackendPort / -FrontendPort)."
}

function Test-OllamaUp([string]$BaseUrl) {
    try {
        $null = Invoke-RestMethod -Uri "$BaseUrl/api/tags" -TimeoutSec 3
        return $true
    } catch {
        return $false
    }
}

function Test-OllamaModel([string]$BaseUrl, [string]$Model) {
    $tags = Invoke-RestMethod -Uri "$BaseUrl/api/tags" -TimeoutSec 10
    $names = @($tags.models | ForEach-Object { $_.name })
    return ($names -contains $Model) -or ($names -contains "${Model}:latest")
}

# Polls $Url until it answers or $TimeoutSec passes. Fails early if $Process exits.
function Wait-Http([string]$Url, [int]$TimeoutSec, [System.Diagnostics.Process]$Process, [string]$What) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if ($Process -and $Process.HasExited) {
            throw "The $What exited during startup (exit code $($Process.ExitCode)). See its output above."
        }
        try {
            $null = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            return
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    throw "The $What did not answer at $Url within $TimeoutSec seconds."
}

# Starts a process that shares this console (its output appears here and it receives Ctrl+C).
function Start-AppProcess([string]$What, [string]$FilePath, [string[]]$ArgumentList, [string]$WorkingDirectory) {
    $process = Start-Process -FilePath $FilePath -ArgumentList $ArgumentList -WorkingDirectory $WorkingDirectory -NoNewWindow -PassThru
    $null = $process.Handle   # keep the handle so ExitCode is available after the process exits
    $script:Services += [pscustomobject]@{ Name = $What; Process = $process; SharesConsole = $true }
    return $process
}

$script:Services = @()
$exitCode = 0

try {
    Write-Host 'RED THREAD - local start' -ForegroundColor Cyan

    # ---------------------------------------------------------------- settings
    Write-Step 'Settings'
    Import-DotEnv (Join-Path $BackendDir '.env')

    if ($BackendPort -eq 0) { $BackendPort = [int](Get-Setting 'API_PORT' '8000') }
    $env:API_PORT = "$BackendPort"
    $apiHost = Get-Setting 'API_HOST' '127.0.0.1'
    $probeHost = if ($apiHost -in @('0.0.0.0', '::')) { '127.0.0.1' } else { $apiHost }
    $apiBase = "http://${probeHost}:$BackendPort/api/v1"
    $gameUrl = "http://127.0.0.1:$FrontendPort/"

    $frontendOrigins = "http://localhost:$FrontendPort,http://127.0.0.1:$FrontendPort"
    if (-not $env:API_CORS_ORIGINS) {
        $env:API_CORS_ORIGINS = $frontendOrigins
    } elseif ($env:API_CORS_ORIGINS -notmatch [regex]::Escape("127.0.0.1:$FrontendPort")) {
        Write-Warn "API_CORS_ORIGINS ($env:API_CORS_ORIGINS) does not include http://127.0.0.1:$FrontendPort; the browser may block API calls."
    }
    if (-not $env:VITE_API_BASE_URL) { $env:VITE_API_BASE_URL = $apiBase }
    $env:PYTHONUNBUFFERED = '1'

    Write-Note "Backend API:  $apiBase"
    Write-Note "Frontend:     $gameUrl"
    Write-Note "CORS origins: $env:API_CORS_ORIGINS"

    Assert-PortFree $BackendPort 'backend'
    Assert-PortFree $FrontendPort 'frontend'

    # ---------------------------------------------------------------- tools
    Write-Step 'Checking tools'
    $python = Find-Python
    if (-not $python) {
        throw 'Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ and reopen the terminal.'
    }
    Write-Ok "Python $($python.Version)"

    if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
        throw 'Node.js was not found. Install the current LTS from https://nodejs.org/ and reopen the terminal.'
    }
    $nodeVersion = [version]((& node --version).Trim().TrimStart('v'))
    $nodeOk = ($nodeVersion.Major -eq 20 -and $nodeVersion.Minor -ge 19) -or
              ($nodeVersion.Major -eq 22 -and $nodeVersion.Minor -ge 12) -or
              ($nodeVersion.Major -ge 23)
    if (-not $nodeOk) { throw "Node.js $nodeVersion is too old for Vite 7. Install 20.19+ or 22.12+ from https://nodejs.org/." }
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm was not found. Reinstall Node.js from https://nodejs.org/.' }
    Write-Ok "Node.js $nodeVersion"

    # ---------------------------------------------------------------- local LLM
    Write-Step 'Local LLM'
    $llmBackend = (Get-Setting 'LLM_BACKEND' 'ollama').ToLowerInvariant()
    if ($NoLlm) {
        Write-Warn 'Skipped (-NoLlm). Interrogating suspects will fail until a model server is running.'
    } elseif ($llmBackend -ne 'ollama') {
        Write-Note "LLM_BACKEND is '$llmBackend'; start that model server yourself. Skipping Ollama."
    } else {
        $ollamaUrl = (Get-Setting 'OLLAMA_BASE_URL' 'http://127.0.0.1:11434').TrimEnd('/')
        # This startup script intentionally pins Red Thread to Qwen 2.5 7B.
        # This prevents an older OLLAMA_MODEL value in backend\.env from selecting the 3B model.
        $model = $DefaultModel
        $ollama = Get-Command ollama -ErrorAction SilentlyContinue
        # The ollama CLI (serve and pull) finds its server through OLLAMA_HOST.
        if (-not $env:OLLAMA_HOST) { $env:OLLAMA_HOST = ([uri]$ollamaUrl).Authority }

        $ollamaUp = Test-OllamaUp $ollamaUrl
        if ($ollamaUp) {
            Write-Ok "Ollama is running at $ollamaUrl"
        } elseif (-not $ollama) {
            Write-Warn 'Ollama is not installed (https://ollama.com). The game will start, but suspects cannot answer.'
        } else {
            Write-Note "Starting 'ollama serve' in the background..."
            $ollamaProcess = Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden -PassThru
            $null = $ollamaProcess.Handle
            $script:Services += [pscustomobject]@{ Name = 'Ollama'; Process = $ollamaProcess; SharesConsole = $false }
            Wait-Http "$ollamaUrl/api/tags" 30 $ollamaProcess 'Ollama server'
            $ollamaUp = $true
            Write-Ok "Ollama is running at $ollamaUrl (PID $($ollamaProcess.Id)); it stops when this script stops"
        }

        if ($ollamaUp) {
            if (Test-OllamaModel $ollamaUrl $model) {
                Write-Ok "Model $model is installed"
            } elseif ($ollama) {
                Write-Note "Downloading model $model (several GB; first run only)..."
                Invoke-Native "'ollama pull $model' failed. Check your internet connection and free disk space." $ollama.Source @('pull', $model)
                Write-Ok "Model $model is installed"
            } else {
                Write-Warn "Model $model is missing from $ollamaUrl. Run: ollama pull $model"
            }
        }
    }

    # ---------------------------------------------------------------- backend
    Write-Step 'Backend dependencies'
    $venvDir = Join-Path $BackendDir '.venv'
    $venvPython = Join-Path $venvDir 'Scripts\python.exe'
    $requirements = Join-Path $BackendDir 'requirements.txt'
    $requirementsStamp = Join-Path $venvDir '.requirements.sha256'

    if (-not (Test-Path -LiteralPath $venvPython)) {
        Write-Note 'Creating backend\.venv...'
        Invoke-Native 'Could not create the virtual environment in backend\.venv.' $python.Exe (@($python.Args) + @('-m', 'venv', $venvDir))
    }
    if (Test-Stamp $requirements $requirementsStamp) {
        Write-Ok 'Python packages are up to date'
    } else {
        Write-Note 'Installing Python packages (first run takes a minute)...'
        Invoke-Native 'pip install failed. See the messages above.' $venvPython @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', $requirements)
        Save-Stamp $requirements $requirementsStamp
        Write-Ok 'Python packages installed'
    }

    # ---------------------------------------------------------------- frontend
    Write-Step 'Frontend dependencies'
    $packageLock = Join-Path $FrontendDir 'package-lock.json'
    $npmStamp = Join-Path $FrontendDir 'node_modules\.package-lock.sha256'
    $viteEntry = 'node_modules\vite\bin\vite.js'

    if ((Test-Path -LiteralPath (Join-Path $FrontendDir $viteEntry)) -and (Test-Stamp $packageLock $npmStamp)) {
        Write-Ok 'npm packages are up to date'
    } else {
        Write-Note 'Installing npm packages (npm ci)...'
        Push-Location $FrontendDir
        try {
            Invoke-Native 'npm ci failed. See the messages above.' 'npm' @('ci', '--no-audit', '--no-fund')
        } finally {
            Pop-Location
        }
        Save-Stamp $packageLock $npmStamp
        Write-Ok 'npm packages installed'
    }

    # ---------------------------------------------------------------- start
    Write-Step 'Starting backend'
    $backendProcess = Start-AppProcess 'Backend' $venvPython @('main.py') $BackendDir
    Wait-Http "$apiBase/health" 60 $backendProcess 'backend'
    Write-Ok "Backend is up (PID $($backendProcess.Id))"

    try {
        $null = Invoke-RestMethod -Uri "$apiBase/health/ready" -TimeoutSec 15
        Write-Ok 'Backend reports ready (case data, sessions and LLM all OK)'
    } catch {
        $details = $null
        try { $details = ($_.ErrorDetails.Message | ConvertFrom-Json).error.details } catch { }
        if ($details) { $details | ForEach-Object { Write-Warn "Not ready: $_" } }
        else { Write-Warn "Could not read $apiBase/health/ready" }
    }

    Write-Step 'Starting frontend'
    # Vite is run with node directly (not through npm.cmd) so Ctrl+C does not trigger
    # cmd's "Terminate batch job (Y/N)?" prompt.
    $nodeExe = (Get-Command node).Source
    $frontendProcess = Start-AppProcess 'Frontend' $nodeExe @($viteEntry, '--host', '127.0.0.1', '--port', "$FrontendPort", '--strictPort') $FrontendDir
    Wait-Http $gameUrl 60 $frontendProcess 'frontend'
    Write-Ok "Frontend is up (PID $($frontendProcess.Id))"

    Write-Host ''
    Write-Host "  Game:      $gameUrl" -ForegroundColor Green
    Write-Host "  API docs:  $apiBase/docs" -ForegroundColor Green
    Write-Host '  Press Ctrl+C to stop.' -ForegroundColor Green
    Write-Host ''

    if (-not $NoBrowser) { Start-Process $gameUrl }

    while ($true) {
        foreach ($service in $script:Services) {
            if ($service.Process.HasExited) {
                throw "$($service.Name) stopped unexpectedly (exit code $($service.Process.ExitCode))."
            }
        }
        Start-Sleep -Milliseconds 500
    }
} catch {
    Write-Host "`nERROR: $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 1
} finally {
    # Reached on Ctrl+C (exit code still 0) or after an error (exit code 1).
    $ErrorActionPreference = 'SilentlyContinue'
    $running = @($script:Services | Where-Object { -not $_.Process.HasExited })
    if ($running.Count -gt 0) {
        Write-Host "`nStopping: $(($running | ForEach-Object { $_.Name }) -join ', ')..." -ForegroundColor Cyan
        foreach ($service in $running) {
            # On Ctrl+C the processes sharing this console got the signal too: let them shut down cleanly.
            $graceful = $exitCode -eq 0 -and $service.SharesConsole
            if (-not ($graceful -and $service.Process.WaitForExit(5000))) {
                & taskkill.exe /T /F /PID $service.Process.Id 2>&1 | Out-Null
            }
        }
        Write-Host 'Stopped.' -ForegroundColor Cyan
    }
}
exit $exitCode
