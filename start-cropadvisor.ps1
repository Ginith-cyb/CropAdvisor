param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location -LiteralPath $root

Write-Host ""
Write-Host "=== CropAdvisor Startup ===" -ForegroundColor Green

$requiredFiles = @(
    "backend\.venv\Scripts\python.exe",
    "backend\.env",
    "backend\run_server.py",
    "voice\.venv\Scripts\python.exe",
    "voice\.venv-indic\Scripts\python.exe",
    "frontend\.env.local",
    "frontend\node_modules\.bin\vite.cmd"
)

foreach ($file in $requiredFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $file))) {
        throw "Missing required file: $file. Complete local setup first."
    }
}

Get-Command npm.cmd -ErrorAction Stop | Out-Null
$powerShellExe = (Get-Command powershell.exe).Source

Write-Host "Local dependencies and configuration: OK" -ForegroundColor Green

function Test-ListeningPort {
    param([int]$Port)

    $listeners = Get-NetTCPConnection `
        -LocalPort $Port `
        -State Listen `
        -ErrorAction SilentlyContinue

    return ($null -ne $listeners)
}

function Start-CropService {
    param(
        [string]$Name,
        [int]$Port,
        [string]$Command
    )

    if (Test-ListeningPort -Port $Port) {
        Write-Host "$Name port $Port is already occupied. Skipping duplicate launch." -ForegroundColor Yellow
        return
    }

    $encoded = [Convert]::ToBase64String(
        [System.Text.Encoding]::Unicode.GetBytes($Command)
    )

    Start-Process `
        -FilePath $powerShellExe `
        -WorkingDirectory $root `
        -ArgumentList @(
            "-NoProfile",
            "-NoExit",
            "-EncodedCommand",
            $encoded
        )

    Write-Host "Starting $Name on port $Port..." -ForegroundColor Cyan
}

function Wait-CropService {
    param(
        [string]$Name,
        [string]$Url,
        [string]$Expected,
        [int]$TimeoutSeconds
    )

    Write-Host "Waiting for $Name readiness..."

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest `
                -Uri $Url `
                -UseBasicParsing `
                -TimeoutSec 3

            if ($response.StatusCode -eq 200 -and
                $response.Content -match $Expected) {

                Write-Host "$Name is responding." -ForegroundColor Green
                return
            }
        }
        catch {
            # Service may still be starting or loading models.
        }

        Start-Sleep -Seconds 3
    }

    throw "$Name did not become ready. Check its service terminal."
}

if (-not (Test-ListeningPort -Port 5173)) {
    Write-Host "Building production frontend..." -ForegroundColor Cyan

    & npm.cmd --prefix frontend run build

    if ($LASTEXITCODE -ne 0) {
        throw "Production frontend build failed."
    }
}

$backendCommand = @(
    '$Host.UI.RawUI.WindowTitle = "CropAdvisor Backend"'
    '& .\backend\.venv\Scripts\python.exe backend\run_server.py --host 127.0.0.1 --port 8000'
) -join "`n"

$voiceCommand = @(
    '$Host.UI.RawUI.WindowTitle = "CropAdvisor Voice AI"'
    '$env:VOICE_WORKER_STARTUP_TIMEOUT_S = "300"'
    '$env:OFFLINE_TTS_TIMEOUT_S = "120"'
    '$env:HF_HUB_OFFLINE = "1"'
    '$env:TRANSFORMERS_OFFLINE = "1"'
    '& .\voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1'
) -join "`n"

$frontendCommand = @(
    '$Host.UI.RawUI.WindowTitle = "CropAdvisor Frontend"'
    '& npm.cmd --prefix frontend run preview -- --host localhost --strictPort'
) -join "`n"

Start-CropService `
    -Name "Backend" `
    -Port 8000 `
    -Command $backendCommand

Start-CropService `
    -Name "Voice AI" `
    -Port 8001 `
    -Command $voiceCommand

Start-CropService `
    -Name "Frontend" `
    -Port 5173 `
    -Command $frontendCommand

Wait-CropService `
    -Name "Backend" `
    -Url "http://127.0.0.1:8000/health" `
    -Expected "CropAdvisor Backend" `
    -TimeoutSeconds 60

Wait-CropService `
    -Name "Frontend" `
    -Url "http://localhost:5173/" `
    -Expected "CropAdvisor" `
    -TimeoutSeconds 60

Wait-CropService `
    -Name "Voice AI" `
    -Url "http://127.0.0.1:8001/health" `
    -Expected "cropadvisor-voice" `
    -TimeoutSeconds 300

Write-Host ""
Write-Host "All CropAdvisor services are responding." -ForegroundColor Green
Write-Host "Website: http://localhost:5173/" -ForegroundColor Green

if (-not $NoBrowser) {
    Start-Process "http://localhost:5173/"
}
