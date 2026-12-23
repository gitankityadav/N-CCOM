$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'postgres-config.ps1')

function Assert-ManagedBlock([string]$Path, [string]$ExpectedHost, [int]$ExpectedPort) {
    $text = [IO.File]::ReadAllText($Path)
    $lines = [regex]::Split($text.TrimEnd("`r", "`n"), "\r\n|\n|\r")
    $markerCount = [regex]::Matches($text, '(?m)^# Care Compass managed local PostgreSQL settings$').Count
    if ($markerCount -ne 1) { throw "Expected exactly one managed block in $Path; found $markerCount." }
    if ($lines.Count -lt 3 -or $lines[$lines.Count - 3] -ne '# Care Compass managed local PostgreSQL settings') {
        throw "The managed block is not at the end of $Path"
    }
    $escapedHost = $ExpectedHost.Replace("'", "''")
    if ($lines[$lines.Count - 2] -notmatch "^listen_addresses = '$([regex]::Escape($escapedHost))'(?:\s+#.*)?$") {
        throw "The managed listen_addresses value is incorrect in $Path"
    }
    if ($lines[$lines.Count - 1] -notmatch "^port = $ExpectedPort(?:\s+#.*)?$") {
        throw "The managed port value is incorrect in $Path"
    }
}

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) "care-compass-postgres-config-test-$([Guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $tempRoot | Out-Null
try {
    # New initdb-style config: defaults are commented out.
    $newConfig = Join-Path $tempRoot 'new-cluster-postgresql.conf'
    [IO.File]::WriteAllText($newConfig, "#listen_addresses = 'localhost'`n#port = 5432`n")
    $null = Set-LocalPostgresConfig -ConfigPath $newConfig -ListenAddresses '127.0.0.1' -Port 55432
    Assert-ManagedBlock -Path $newConfig -ExpectedHost '127.0.0.1' -ExpectedPort 55432
    if (Set-LocalPostgresConfig -ConfigPath $newConfig -ListenAddresses '127.0.0.1' -Port 55432) {
        throw 'Reapplying unchanged settings should be idempotent.'
    }

    # Existing config: comments, unrelated settings, includes, and inline
    # comments on active assignments must survive an update.
    $existingConfig = Join-Path $tempRoot 'existing-cluster-postgresql.conf'
    $fixture = @'
# Keep this file-level comment.
max_connections = 100 # Keep unrelated setting and comment.
include = 'custom.conf' # Keep include directive comment.
listen_addresses = 'localhost' # Preserve listen comment.
port = 5432 # Preserve port comment.
'@
    [IO.File]::WriteAllText($existingConfig, $fixture.Replace("`r`n", "`n") + "`n")
    $null = Set-LocalPostgresConfig -ConfigPath $existingConfig -ListenAddresses '127.0.0.1' -Port 55432
    Assert-ManagedBlock -Path $existingConfig -ExpectedHost '127.0.0.1' -ExpectedPort 55432
    $text = [IO.File]::ReadAllText($existingConfig)
    foreach ($preserved in @(
        '# Keep this file-level comment.',
        'max_connections = 100 # Keep unrelated setting and comment.',
        "include = 'custom.conf' # Keep include directive comment.",
        "listen_addresses = '127.0.0.1' # Preserve listen comment.",
        'port = 55432 # Preserve port comment.'
    )) {
        if (-not $text.Contains($preserved)) { throw "Expected existing config content to be preserved: $preserved" }
    }

    # A hash inside a quoted PostgreSQL value is data; only the later hash
    # starts the trailing comment that must survive rewriting.
    $hashValueConfig = Join-Path $tempRoot 'quoted-hash-postgresql.conf'
    [IO.File]::WriteAllText($hashValueConfig, "listen_addresses = 'old#host' # Genuine trailing comment`nport = 5432`n")
    $null = Set-LocalPostgresConfig -ConfigPath $hashValueConfig -ListenAddresses '127.0.0.1' -Port 55432
    $hashValueText = [IO.File]::ReadAllText($hashValueConfig)
    if (-not $hashValueText.Contains("listen_addresses = '127.0.0.1' # Genuine trailing comment")) {
        throw 'The hash inside a quoted value was mistaken for the trailing comment delimiter.'
    }

    # Doubled single quotes stay inside the value while scanning for the
    # genuine comment after its closing quote.
    $doubledQuoteConfig = Join-Path $tempRoot 'doubled-quote-postgresql.conf'
    [IO.File]::WriteAllText($doubledQuoteConfig, "listen_addresses = 'old''host' # Comment after doubled quote`nport = 5432`n")
    $null = Set-LocalPostgresConfig -ConfigPath $doubledQuoteConfig -ListenAddresses '127.0.0.1' -Port 55432
    $doubledQuoteText = [IO.File]::ReadAllText($doubledQuoteConfig)
    if (-not $doubledQuoteText.Contains("listen_addresses = '127.0.0.1' # Comment after doubled quote")) {
        throw 'The trailing comment after a doubled single quote was not preserved.'
    }

    # Multiple changes replace one managed block, and the final settings win.
    $null = Set-LocalPostgresConfig -ConfigPath $existingConfig -ListenAddresses 'localhost' -Port 5433
    $null = Set-LocalPostgresConfig -ConfigPath $existingConfig -ListenAddresses '::1' -Port 64321
    Assert-ManagedBlock -Path $existingConfig -ExpectedHost '::1' -ExpectedPort 64321
    $text = [IO.File]::ReadAllText($existingConfig)
    if ($text -match "(?m)^# Care Compass managed local PostgreSQL settings\r?\nlisten_addresses = 'localhost'\r?\nport = 5433$") {
        throw 'A prior managed block remained after repeated updates.'
    }

    # Invalid input must fail before changing the fixture.
    $beforeInvalid = [IO.File]::ReadAllText($existingConfig)
    try {
        $null = Set-LocalPostgresConfig -ConfigPath $existingConfig -ListenAddresses "127.0.0.1`nlisten_addresses = '*'" -Port 5432
        throw 'A multiline DB_HOST was unexpectedly accepted.'
    } catch {
        if ($_.Exception.Message -eq 'A multiline DB_HOST was unexpectedly accepted.') { throw }
        if ($_.Exception.Message -notmatch 'single-line') { throw }
    }
    if ([IO.File]::ReadAllText($existingConfig) -cne $beforeInvalid) { throw 'Invalid multiline input changed the original config.' }

    # A missing file fails without creating the target or its temp file.
    $missingConfig = Join-Path $tempRoot 'missing-postgresql.conf'
    try {
        $null = Set-LocalPostgresConfig -ConfigPath $missingConfig -ListenAddresses '127.0.0.1' -Port 55432
        throw 'A missing config file was unexpectedly accepted.'
    } catch {
        if ($_.Exception.Message -eq 'A missing config file was unexpectedly accepted.') { throw }
        if ($_.Exception.Message -notmatch 'configuration file is missing') { throw }
    }
    if (Test-Path -LiteralPath $missingConfig) { throw 'The helper created a replacement for a missing config file.' }
    if (Test-Path -LiteralPath "$missingConfig.care-compass-tmp") { throw 'The helper left a temporary file for a missing config.' }

    # Deny delete/rename sharing while allowing the helper to read the file and
    # write its temp file. Replacement must fail without altering the original.
    $lockedConfig = Join-Path $tempRoot 'locked-postgresql.conf'
    $lockedFixture = "# Original locked fixture.`nmax_connections = 80`n"
    [IO.File]::WriteAllText($lockedConfig, $lockedFixture)
    $lock = [IO.File]::Open($lockedConfig, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $replacementFailed = $false
    try {
        try {
            $null = Set-LocalPostgresConfig -ConfigPath $lockedConfig -ListenAddresses '127.0.0.1' -Port 55432
        } catch {
            $replacementFailed = $true
        }
    } finally {
        $lock.Dispose()
    }
    if (-not $replacementFailed) { throw 'The locked-file replacement unexpectedly succeeded.' }
    if ([IO.File]::ReadAllText($lockedConfig) -cne $lockedFixture) { throw 'A failed replacement changed the original config.' }
    if (Test-Path -LiteralPath "$lockedConfig.care-compass-tmp") { throw 'A failed replacement left its temporary file behind.' }

    Write-Output 'PASS: initdb-style config, final block placement, and idempotence.'
    Write-Output 'PASS: comments, unrelated settings, include directives, and trailing comments are preserved.'
    Write-Output 'PASS: comment scanning handles quoted hashes and doubled single quotes.'
    Write-Output 'PASS: repeated updates retain one managed block with the latest values.'
    Write-Output 'PASS: multiline host, missing file, and failed replacement leave original files intact.'
} finally {
    Remove-Item -LiteralPath $tempRoot -Recurse -Force
}
