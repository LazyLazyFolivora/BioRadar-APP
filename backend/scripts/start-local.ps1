param([switch]$SkipDocker)
$ErrorActionPreference = 'Stop'
$backendPath = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $backendPath
$pythonPath = Join-Path $backendPath '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Create .venv and install requirements first; see README.md.' }
if (-not (Test-Path -LiteralPath (Join-Path $backendPath '.env'))) {
    & $pythonPath -m radar_backend.cli init-local
    if ($LASTEXITCODE -ne 0) { throw 'Local configuration failed' }
}
if (-not $SkipDocker) {
    docker --context desktop-linux compose up -d --wait postgres
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL startup failed' }
}
& $pythonPath -m radar_backend.cli migrate
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed' }
& $pythonPath -m radar_backend.cli import-presets
if ($LASTEXITCODE -ne 0) { throw 'Preset import failed' }
foreach ($entry in @(@{Name='api'; Args='-m radar_backend.cli serve'}, @{Name='worker'; Args='-m radar_backend.cli supervise-worker --schedule'})) {
    $pidFile = Join-Path $backendPath "artifacts/$($entry.Name).pid"
    if (Test-Path -LiteralPath $pidFile) {
        $prior = Get-Process -Id (Get-Content -LiteralPath $pidFile) -ErrorAction SilentlyContinue
        if ($prior) { Write-Output "$($entry.Name) already running with PID $($prior.Id)"; continue }
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $backendPath 'artifacts') | Out-Null
    $process = Start-Process -FilePath $pythonPath -ArgumentList $entry.Args -WorkingDirectory $backendPath -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $backendPath "artifacts/$($entry.Name).out.log") -RedirectStandardError (Join-Path $backendPath "artifacts/$($entry.Name).err.log")
    $process.Id | Set-Content -LiteralPath $pidFile
}
$ready = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:18765/health/ready' -TimeoutSec 2
        if ($health.status -eq 'ok') { $ready = $true; break }
    } catch { }
    Start-Sleep -Milliseconds 200
}
if (-not $ready) { throw 'API did not become ready. Inspect artifacts/api.err.log.' }
Write-Output 'Admin http://127.0.0.1:18765/admin/ | API http://127.0.0.1:18765/docs | Client http://127.0.0.1:18765/app/'
Write-Output 'App credentials: .local-access.txt | Admin credentials: .local-admin-access.txt (after create-admin). Scheduling follows saved configuration.'
