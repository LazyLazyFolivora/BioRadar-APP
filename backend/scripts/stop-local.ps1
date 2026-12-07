$ErrorActionPreference = 'Stop'
$backendPath = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
foreach ($name in @('api', 'worker')) {
    $pidFile = Join-Path $backendPath "artifacts/$name.pid"
    if (-not (Test-Path -LiteralPath $pidFile)) { continue }
    $processId = [int](Get-Content -LiteralPath $pidFile)
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $processId"
    if ($process) {
        if ($process.CommandLine -notmatch 'radar_backend\.cli' -or $process.ExecutablePath -notlike "$backendPath*") {
            throw "PID $processId no longer belongs to this backend; no process stopped."
        }
        & taskkill.exe /PID $processId /T /F | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to stop backend PID $processId" }
    }
    Remove-Item -LiteralPath $pidFile
}
Write-Output 'Stopped this backend API and worker. PostgreSQL data/container preserved.'
