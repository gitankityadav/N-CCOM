param([int]$Port = 0, [switch]$EnableScheduler)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $repoRoot 'scripts\env.ps1')
$settings = Read-RootEnv $repoRoot
if ($Port -gt 0 -and $Port -ne [int](Require-RootValue $settings 'BACKEND_PORT')) {
    throw 'Set BACKEND_PORT in the root .env to change the API port.'
}
if ($EnableScheduler) {
    & (Join-Path $PSScriptRoot 'run-local.ps1') -EnableScheduler
} else {
    & (Join-Path $PSScriptRoot 'run-local.ps1')
}
exit $LASTEXITCODE
