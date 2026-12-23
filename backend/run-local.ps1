param([switch]$EnableScheduler)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $repoRoot 'scripts\env.ps1')
$settings = Read-RootEnv $repoRoot
Import-RootEnv $settings
$hostName = Require-RootValue $settings 'BACKEND_HOST'
$port = Require-RootValue $settings 'BACKEND_PORT'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
if ($EnableScheduler) { $env:CARECOMPASS_ENABLE_AUTOMATION_SCHEDULER = 'true' }
Push-Location -LiteralPath $PSScriptRoot
try {
    & $python -m uvicorn app.main:app --host $hostName --port $port
    $uvicornExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $uvicornExitCode
