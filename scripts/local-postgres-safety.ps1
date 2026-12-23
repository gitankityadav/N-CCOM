function Test-PostgresPortOccupied {
    param([Parameter(Mandatory=$true)][int]$PgIsReadyExitCode)

    # pg_isready returns 0 when accepting connections and 1 when a server
    # responds but rejects them. Both mean the endpoint is already occupied.
    return $PgIsReadyExitCode -in @(0, 1)
}

function Get-LocalDatabaseSeedAction {
    param(
        [Parameter(Mandatory=$true)][bool]$DatabaseCreatedThisRun,
        [Parameter(Mandatory=$true)][bool]$SeedMarkerExists,
        [bool]$ExistingDatabaseIsEmpty = $false
    )

    if ($DatabaseCreatedThisRun) { return 'Initialize' }
    if ($SeedMarkerExists) { return 'Skip' }
    if ($ExistingDatabaseIsEmpty) { return 'Initialize' }

    throw 'The seed marker is missing for an existing local database. Refusing automatic workbook import and ICU data normalization; inspect and back up the existing database before deciding on a separate recovery action.'
}
