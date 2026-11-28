$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendRoot = Join-Path $ProjectRoot 'backend'
$FrontendRoot = Join-Path $ProjectRoot 'frontend'
$BackendPython = Join-Path $BackendRoot 'venv\Scripts\python.exe'
$FrontendPackage = Join-Path $FrontendRoot 'package.json'
$BackendRequirements = Join-Path $BackendRoot 'requirements.txt'
$FrontendLock = Join-Path $FrontendRoot 'package-lock.json'
$ModelStartupTimeoutSeconds = 600

function Assert-ExitCode {
    param([string]$Action)
    if ($LASTEXITCODE -ne 0) {
        throw "$Action failed with exit code $LASTEXITCODE."
    }
}

function ConvertTo-PowerShellLiteral {
    param([string]$Value)
    return "'" + $Value.Replace("'", "''") + "'"
}

function ConvertTo-EncodedCommand {
    param([string]$Command)
    return [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Command))
}

function Test-PortAvailable {
    param([int]$Port)
    $listener = New-Object System.Net.Sockets.TcpListener([Net.IPAddress]::Loopback, $Port)
    try {
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        $listener.Stop()
    }
}

function Ensure-LocalJwtSecret {
    $envPath = Join-Path $BackendRoot '.env'
    $examplePath = Join-Path $BackendRoot '.env.example'

    if (-not (Test-Path -LiteralPath $envPath)) {
        if (-not (Test-Path -LiteralPath $examplePath)) {
            throw "Backend environment template was not found at $examplePath"
        }
        Copy-Item -LiteralPath $examplePath -Destination $envPath
        Write-Host 'Created backend\.env from its example.' -ForegroundColor Yellow
    }

    $content = [IO.File]::ReadAllText($envPath)
    $secretMatch = [regex]::Match($content, '(?m)^JWT_SECRET_KEY=(.*)$')
    if ($secretMatch.Success -and $secretMatch.Groups[1].Value.Trim().Length -ge 32) {
        return
    }

    $secret = [Guid]::NewGuid().ToString('N') + [Guid]::NewGuid().ToString('N')
    if ($secretMatch.Success) {
        $content = [regex]::Replace($content, '(?m)^JWT_SECRET_KEY=.*$', "JWT_SECRET_KEY=$secret", 1)
    } else {
        $content = $content.TrimEnd() + "`r`nJWT_SECRET_KEY=$secret`r`n"
    }
    [IO.File]::WriteAllText($envPath, $content, (New-Object Text.UTF8Encoding($false)))
    Write-Host 'Generated a local JWT key in the ignored backend\.env file.' -ForegroundColor Yellow
}

if (-not (Test-Path -LiteralPath (Join-Path $BackendRoot 'main.py'))) {
    throw "Backend was not found at $BackendRoot"
}
if (-not (Test-Path -LiteralPath $FrontendPackage)) {
    throw "Frontend was not found at $FrontendRoot"
}
if (-not (Test-Path -LiteralPath $BackendRequirements)) {
    throw "Backend requirements were not found at $BackendRequirements"
}

$PythonLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
if (-not $PythonLauncher) {
    $PythonLauncher = Get-Command python.exe -ErrorAction SilentlyContinue
}
if (-not $PythonLauncher) {
    throw 'Python 3 was not found. Install Python 3 and try again.'
}
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw 'Node.js and npm were not found. Install Node.js LTS and try again.'
}

if (-not (Test-Path -LiteralPath $BackendPython)) {
    Write-Host 'Creating the backend Python virtual environment...' -ForegroundColor Cyan
    if ($PythonLauncher.Name -eq 'py.exe') {
        & $PythonLauncher.Source -3 -m venv (Join-Path $BackendRoot 'venv')
    } else {
        & $PythonLauncher.Source -m venv (Join-Path $BackendRoot 'venv')
    }
    Assert-ExitCode 'Creating the backend virtual environment'
}

& $BackendPython -c 'import cv2, fastapi, google.genai, huggingface_hub, httpx, jwt, numpy, PIL, pydantic, sqlalchemy, torch, torchvision, uvicorn, dotenv, pytorch_grad_cam'
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Installing backend Python dependencies. This may take several minutes...' -ForegroundColor Cyan
    & $BackendPython -m pip install -r $BackendRequirements
    Assert-ExitCode 'Installing backend dependencies'
}

if (-not (Test-Path -LiteralPath (Join-Path $FrontendRoot 'node_modules\.bin\tsx.cmd'))) {
    Write-Host 'Installing frontend Node.js dependencies. This may take several minutes...' -ForegroundColor Cyan
    Push-Location $FrontendRoot
    try {
        if (Test-Path -LiteralPath $FrontendLock) {
            & npm.cmd ci
        } else {
            & npm.cmd install
        }
        Assert-ExitCode 'Installing frontend dependencies'
    } finally {
        Pop-Location
    }
}

Ensure-LocalJwtSecret

foreach ($port in @(8000, 3000)) {
    if (-not (Test-PortAvailable -Port $port)) {
        throw "Port $port is already in use. Close the other service using that port, then run this launcher again."
    }
}

$backendPathLiteral = ConvertTo-PowerShellLiteral $BackendRoot
$pythonPathLiteral = ConvertTo-PowerShellLiteral $BackendPython
$backendCommand = @"
`$env:PRELOAD_MODELS = 'true'
`$env:HF_MODEL1_REPO = 'epsrbtcs/model1_mri_vs_nonmri'
`$env:HF_MODEL1_FILENAME = 'best_model1.pth'
`$env:HF_MODEL2_REPO = 'epsrbtcs/model2_mri_classifier'
`$env:HF_MODEL2_FILENAME = 'best_model2.pth'
`$env:PYTHONUNBUFFERED = '1'
Set-Location -LiteralPath $backendPathLiteral
Write-Host 'Loading both MRI models from the configured Hugging Face repositories...' -ForegroundColor Cyan
& $pythonPathLiteral -m uvicorn main:app --host 127.0.0.1 --port 8000
if (`$LASTEXITCODE -ne 0) {
    Write-Host "Backend exited with code `$LASTEXITCODE." -ForegroundColor Red
    Read-Host 'Press Enter to close this window'
}
"@

$frontendPathLiteral = ConvertTo-PowerShellLiteral $FrontendRoot
$frontendCommand = @"
Set-Location -LiteralPath $frontendPathLiteral
& npm.cmd run dev
if (`$LASTEXITCODE -ne 0) {
    Write-Host "Frontend exited with code `$LASTEXITCODE." -ForegroundColor Red
    Read-Host 'Press Enter to close this window'
}
"@

Write-Host 'Starting the backend and preloading both Hugging Face models...' -ForegroundColor Green
$backendProcess = Start-Process -FilePath 'powershell.exe' `
    -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', (ConvertTo-EncodedCommand $backendCommand)) `
    -WorkingDirectory $BackendRoot `
    -PassThru

Write-Host 'Starting the frontend...' -ForegroundColor Green
$frontendProcess = Start-Process -FilePath 'powershell.exe' `
    -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', (ConvertTo-EncodedCommand $frontendCommand)) `
    -WorkingDirectory $FrontendRoot `
    -PassThru

$frontendReady = $false
for ($attempt = 0; $attempt -lt 60; $attempt++) {
    if ($frontendProcess.HasExited) {
        throw "Frontend process exited unexpectedly. Check its PowerShell window (process $($frontendProcess.Id))."
    }
    try {
        $null = Invoke-RestMethod -Uri 'http://127.0.0.1:3000/' -TimeoutSec 2
        $frontendReady = $true
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $frontendReady) {
    throw 'Frontend did not become available within 60 seconds. Check its PowerShell window.'
}

Write-Host 'Waiting for the backend and both Hugging Face models to become ready...' -ForegroundColor Cyan
$backendReady = $false
$deadline = (Get-Date).AddSeconds($ModelStartupTimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    if ($backendProcess.HasExited) {
        throw "Backend process exited unexpectedly. Check its PowerShell window (process $($backendProcess.Id))."
    }
    try {
        $ready = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/ready' -TimeoutSec 3
        if ($ready.model1_loaded -and $ready.model2_loaded) {
            $backendReady = $true
            break
        }
    } catch {
        # The API reports 503 until the models finish preloading.
    }
    Start-Sleep -Seconds 3
}
if (-not $backendReady) {
    throw "Backend and both models did not become ready within $ModelStartupTimeoutSeconds seconds. Check the backend window for Hugging Face download errors."
}

Write-Host ''
Write-Host 'ScanSaarthi is ready:' -ForegroundColor Green
Write-Host '  Frontend: http://localhost:3000'
Write-Host '  Backend:  http://127.0.0.1:8000'
Write-Host '  API docs: http://127.0.0.1:8000/docs'
Write-Host '  Readiness: http://127.0.0.1:8000/api/ready'
Write-Host '  Models:   both loaded from Hugging Face (cached locally for future starts)'
Start-Process 'http://localhost:3000'
