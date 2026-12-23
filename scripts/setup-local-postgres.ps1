param()

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'env.ps1')
. (Join-Path $PSScriptRoot 'postgres-config.ps1')
. (Join-Path $PSScriptRoot 'local-postgres-safety.ps1')
$rootConfig = Read-RootEnv $repoRoot
Import-RootEnv $rootConfig
$pgBin = Require-RootValue $rootConfig 'POSTGRES_BIN'
$dataDir = Join-Path $repoRoot '.local\postgres\data'
$secretDir = Join-Path $repoRoot '.local\postgres'
$adminPasswordPath = Join-Path $secretDir 'admin-password'
$appPassword = Require-RootValue $rootConfig 'DB_PASSWORD'
$null = Require-RootValue $rootConfig 'CARECOMPASS_SESSION_SECRET'
$seedMarker = Join-Path $secretDir 'seed-loaded'
$hostAddress = Require-RootValue $rootConfig 'DB_HOST'
$port = [int](Require-RootValue $rootConfig 'DB_PORT')
$databaseName = Require-RootValue $rootConfig 'DB_NAME'
$adminRole = 'care_compass_admin'
$appRole = Require-RootValue $rootConfig 'DB_USER'
foreach ($identifier in @($databaseName, $appRole, $adminRole)) {
    if ($identifier -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') { throw 'DB_NAME and DB_USER must use letters, digits, and underscores, and cannot start with a digit.' }
}

foreach ($tool in @('initdb.exe', 'pg_ctl.exe', 'psql.exe', 'pg_isready.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $pgBin $tool))) {
        throw "PostgreSQL 18 utility is unavailable: $tool"
    }
}

New-Item -ItemType Directory -Force -Path $secretDir | Out-Null

function New-LocalSecret([int]$ByteCount = 48) {
    $bytes = New-Object byte[] $ByteCount
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', 'x').Replace('/', 'y')
}

if (-not (Test-Path -LiteralPath $adminPasswordPath)) {
    [IO.File]::WriteAllText($adminPasswordPath, (New-LocalSecret), [Text.Encoding]::ASCII)
}

if (-not (Test-Path -LiteralPath (Join-Path $dataDir 'PG_VERSION'))) {
    if (Test-Path -LiteralPath $dataDir) {
        throw "The local PostgreSQL data directory is incomplete; inspect it before changing it: $dataDir"
    }
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    & (Join-Path $pgBin 'initdb.exe') -D $dataDir -U $adminRole "--pwfile=$adminPasswordPath" --auth-local=scram-sha-256 --auth-host=scram-sha-256
    if ($LASTEXITCODE -ne 0) { throw 'Could not initialize the isolated PostgreSQL cluster.' }
}

$postmasterPidPath = Join-Path $dataDir 'postmaster.pid'
$pgIsReady = Join-Path $pgBin 'pg_isready.exe'
$clusterRunning = $false
if (Test-Path -LiteralPath $postmasterPidPath) {
    $recordedPid = 0
    $pidLines = Get-Content -LiteralPath $postmasterPidPath
    [void][int]::TryParse($pidLines[0], [ref]$recordedPid)
    $serverProcess = if ($recordedPid -gt 0) { Get-Process -Id $recordedPid -ErrorAction SilentlyContinue } else { $null }
    if ($serverProcess) {
        $recordedDataPath = if ($pidLines.Count -gt 1) { $pidLines[1].Replace('/', '\') } else { '' }
        if ($serverProcess.ProcessName -ne 'postgres' -or $recordedDataPath -ine [IO.Path]::GetFullPath($dataDir)) {
            throw 'The PostgreSQL PID file does not belong to this isolated cluster; refusing to continue.'
        }
        if ($pidLines.Count -lt 6) { throw 'The isolated PostgreSQL PID file is incomplete; refusing to change cluster configuration.' }
        $runningPort = 0
        if (-not [int]::TryParse($pidLines[3], [ref]$runningPort)) { throw 'The isolated PostgreSQL PID file has an invalid port; refusing to change cluster configuration.' }
        $runningAddresses = $pidLines[5].Trim()
        if ($runningPort -ne $port -or $runningAddresses -ne $hostAddress) {
            throw "DB_HOST or DB_PORT differs from the running isolated cluster. Stop Care Compass services with 'npm run local:stop', then stop only this cluster with pg_ctl -D `"$dataDir`" stop -m fast -w, and rerun 'npm run local'. No PostgreSQL configuration was changed."
        }
        & $pgIsReady -h $hostAddress -p $port *> $null
        if ($LASTEXITCODE -ne 0) { throw 'The isolated PostgreSQL process is running but not accepting connections.' }
        $clusterRunning = $true
    } else {
        Remove-Item -LiteralPath $postmasterPidPath -Force
    }
}
if (-not $clusterRunning) {
    & $pgIsReady -h $hostAddress -p $port *> $null
    if (Test-PostgresPortOccupied -PgIsReadyExitCode $LASTEXITCODE) { throw "Configured PostgreSQL port $port is occupied by a server outside this isolated cluster." }
}

# Apply the root .env settings after either initdb or existing-cluster detection.
# Existing active clusters are only rewritten when their live settings already
# match; a required restart is reported above without stopping another process.
$null = Set-LocalPostgresConfig -ConfigPath (Join-Path $dataDir 'postgresql.conf') -ListenAddresses $hostAddress -Port $port

if (-not $clusterRunning) {
    $stdoutPath = Join-Path $secretDir 'postgres.stdout.log'
    $stderrPath = Join-Path $secretDir 'postgres.stderr.log'
    $postgresArgs = "-D `"$dataDir`" -h $hostAddress -p $port"
    Start-Process -FilePath (Join-Path $pgBin 'postgres.exe') -ArgumentList $postgresArgs -WindowStyle Hidden -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath | Out-Null

    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        & $pgIsReady -h $hostAddress -p $port *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw "The isolated PostgreSQL cluster did not become ready on $hostAddress`:$port." }
}

$adminPassword = [IO.File]::ReadAllText($adminPasswordPath).Trim()
$env:PGPASSWORD = $adminPassword
$psql = Join-Path $pgBin 'psql.exe'
$databaseExists = & $psql -X -w -h $hostAddress -p $port -U $adminRole -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname='$databaseName'"
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the isolated local PostgreSQL cluster.' }
$databaseCreatedThisRun = $databaseExists -ne '1'

$roleExists = & $psql -X -w -h $hostAddress -p $port -U $adminRole -d postgres -Atqc "SELECT 1 FROM pg_roles WHERE rolname='$appRole'"
if ($LASTEXITCODE -ne 0) { throw 'Could not authenticate to the isolated PostgreSQL cluster.' }
if ($roleExists -ne '1') {
    $quotedPassword = $appPassword.Replace("'", "''")
    $roleSqlPath = Join-Path $secretDir 'create-app-role.sql'
    [IO.File]::WriteAllText($roleSqlPath, "CREATE ROLE $appRole LOGIN PASSWORD '$quotedPassword';`n", [Text.Encoding]::ASCII)
    try {
        & $psql -X -w -h $hostAddress -p $port -U $adminRole -d postgres -v ON_ERROR_STOP=1 -f $roleSqlPath | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the local application database role.' }
    } finally {
        Remove-Item -LiteralPath $roleSqlPath -Force -ErrorAction SilentlyContinue
    }
} else {
    $quotedPassword = $appPassword.Replace("'", "''")
    & $psql -X -w -h $hostAddress -p $port -U $adminRole -d postgres -v ON_ERROR_STOP=1 -c "ALTER ROLE $appRole WITH PASSWORD '$quotedPassword'" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not synchronize the configured application role password in the isolated cluster.' }
}

if ($databaseCreatedThisRun) {
    & $psql -X -w -h $hostAddress -p $port -U $adminRole -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $databaseName OWNER $appRole" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not create configured database $databaseName." }
}

$databaseUrl = New-ConfiguredDatabaseUrl -DatabaseHost $hostAddress -DatabasePort $port -DatabaseName $databaseName -DatabaseUser $appRole -DatabasePassword $appPassword
$env:DATABASE_URL = $databaseUrl
$env:PGSSLMODE = Require-RootValue $rootConfig 'PGSSLMODE'
$env:PGPASSWORD = $appPassword
$hasSchema = & $psql -X -w -h $hostAddress -p $port -U $appRole -d $databaseName -Atqc "SELECT to_regclass('public.hospitals') IS NOT NULL"
if ($LASTEXITCODE -ne 0) { throw 'Could not connect as the local application role.' }
if ($hasSchema -ne 't') {
    & $psql -X -w -h $hostAddress -p $port -U $appRole -d $databaseName -v ON_ERROR_STOP=1 -f (Join-Path $repoRoot 'server\sql\001_care_compass_schema.sql') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'The local Care Compass schema could not be initialized.' }
}

$existingDatabaseIsEmpty = $false
if (-not $databaseCreatedThisRun -and -not (Test-Path -LiteralPath $seedMarker)) {
    $publicRowCountQuery = "SELECT COALESCE(SUM((xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', schemaname, tablename), false, true, '')))[1]::text::bigint), 0) FROM pg_tables WHERE schemaname = 'public'"
    $publicRowCount = & $psql -X -w -h $hostAddress -p $port -U $appRole -d $databaseName -Atqc $publicRowCountQuery
    if ($LASTEXITCODE -ne 0) { throw 'Could not verify that the existing unseeded local database is empty.' }
    $existingDatabaseIsEmpty = [long]$publicRowCount -eq 0
}
$seedAction = Get-LocalDatabaseSeedAction -DatabaseCreatedThisRun $databaseCreatedThisRun -SeedMarkerExists (Test-Path -LiteralPath $seedMarker) -ExistingDatabaseIsEmpty $existingDatabaseIsEmpty

if ($seedAction -eq 'Initialize') {
    Push-Location (Join-Path $repoRoot 'server')
    try {
        & node scripts/import-workbook.js data/Care_Compass_Synthetic_Data.xlsx
        if ($LASTEXITCODE -ne 0) { throw 'The synthetic workbook import failed; inspect the local database before retrying.' }
    } finally {
        Pop-Location
    }
    & $psql -X -w -h $hostAddress -p $port -U $appRole -d $databaseName -v ON_ERROR_STOP=1 -f (Join-Path $repoRoot 'server\sql\003_normalize_icu_capacity.sql') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'The local ICU capacity data migration failed.' }
    [IO.File]::WriteAllText($seedMarker, 'loaded', [Text.Encoding]::ASCII)
}

Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue

Write-Output "Isolated local PostgreSQL is ready on $hostAddress`:$port."
Write-Output "$databaseName has the repository schema and synthetic workbook data."
