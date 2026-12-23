$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'local-postgres-safety.ps1')

foreach ($exitCode in @(0, 1)) {
    if (-not (Test-PostgresPortOccupied -PgIsReadyExitCode $exitCode)) {
        throw "pg_isready exit code $exitCode must be treated as an occupied endpoint."
    }
}
foreach ($exitCode in @(2, 3)) {
    if (Test-PostgresPortOccupied -PgIsReadyExitCode $exitCode) {
        throw "pg_isready exit code $exitCode must not be treated as a responding server."
    }
}
Write-Output 'PASS: pg_isready exit codes 0 and 1 are occupied; 2 and 3 are not responding.'

$newDatabaseAction = Get-LocalDatabaseSeedAction -DatabaseCreatedThisRun $true -SeedMarkerExists $false
if ($newDatabaseAction -ne 'Initialize') { throw 'A database created by this run should retain first-time seed initialization.' }

$markedDatabaseAction = Get-LocalDatabaseSeedAction -DatabaseCreatedThisRun $false -SeedMarkerExists $true
if ($markedDatabaseAction -ne 'Skip') { throw 'An existing database with a seed marker must skip workbook import and normalization.' }

$emptyUnmarkedDatabaseAction = Get-LocalDatabaseSeedAction -DatabaseCreatedThisRun $false -SeedMarkerExists $false -ExistingDatabaseIsEmpty $true
if ($emptyUnmarkedDatabaseAction -ne 'Initialize') { throw 'An existing empty database with a missing seed marker must be safely recoverable.' }

$newMarkedDatabaseAction = Get-LocalDatabaseSeedAction -DatabaseCreatedThisRun $true -SeedMarkerExists $true
if ($newMarkedDatabaseAction -ne 'Initialize') { throw 'A database created this run must initialize even when an old seed marker exists.' }

$missingMarkerRejected = $false
try {
    $null = Get-LocalDatabaseSeedAction -DatabaseCreatedThisRun $false -SeedMarkerExists $false
} catch {
    $missingMarkerRejected = $_.Exception.Message -match 'missing for an existing local database' -and
        $_.Exception.Message -match 'Refusing automatic workbook import and ICU data normalization'
}
if (-not $missingMarkerRejected) { throw 'An existing database with a missing seed marker was not safely rejected.' }
Write-Output 'PASS: new or verified-empty databases may seed; existing non-empty databases without a marker fail closed.'
