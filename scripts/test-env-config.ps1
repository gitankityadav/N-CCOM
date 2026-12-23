$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env.ps1')

$databaseUser = 'care user@/'
$databasePassword = 'p@ss:/?#%'
$databaseName = 'care compass/local'
$encodedUser = [Uri]::EscapeDataString($databaseUser)
$encodedPassword = [Uri]::EscapeDataString($databasePassword)
$encodedName = [Uri]::EscapeDataString($databaseName)

foreach ($case in @(
    @{ Host = '::1'; UrlHost = '[::1]' },
    @{ Host = '127.0.0.1'; UrlHost = '127.0.0.1' },
    @{ Host = 'db.internal.example'; UrlHost = 'db.internal.example' }
)) {
    $actual = New-ConfiguredDatabaseUrl -DatabaseHost $case.Host -DatabasePort 55432 -DatabaseName $databaseName -DatabaseUser $databaseUser -DatabasePassword $databasePassword
    $expected = "postgresql://${encodedUser}:${encodedPassword}@$($case.UrlHost):55432/$encodedName"
    if ($actual -cne $expected) { throw "Unexpected URL for DB_HOST '$($case.Host)': $actual" }
}

Write-Output 'PASS: IPv6 is bracketed; IPv4 and DNS hosts remain unchanged.'
Write-Output 'PASS: credentials and database name remain URL-encoded.'

$healthyStatus = [pscustomobject]@{ Database = $true; Backend = $true; Frontend = $true; Simulator = $true }
if (@(Get-FailedLocalServiceChecks -Status $healthyStatus).Count -ne 0) {
    throw 'All healthy checks should produce no failed services.'
}
foreach ($case in @(
    @{ Property = 'Database'; Label = 'Database' },
    @{ Property = 'Backend'; Label = 'Backend' },
    @{ Property = 'Frontend'; Label = 'Frontend' },
    @{ Property = 'Simulator'; Label = 'Patient simulator' }
)) {
    $status = [pscustomobject]@{ Database = $true; Backend = $true; Frontend = $true; Simulator = $true }
    $status.($case.Property) = $false
    $failed = @(Get-FailedLocalServiceChecks -Status $status)
    if ($failed.Count -ne 1 -or $failed[0] -ne $case.Label) {
        throw "The failed service check '$($case.Label)' was not reported correctly."
    }
}
Write-Output 'PASS: existing-service readiness requires Database, Backend, Frontend, and Patient simulator.'

$wildcardIpv4Check = Get-LocalBackendCheckBaseUrl -BackendHost '0.0.0.0' -BackendPort 8000 -LocalCheckHost '127.0.0.1' -ConfiguredApiUrl ''
if ($wildcardIpv4Check -ne 'http://127.0.0.1:8000') { throw 'Wildcard IPv4 bind did not use LOCAL_CHECK_HOST.' }
$wildcardIpv6Check = Get-LocalBackendCheckBaseUrl -BackendHost '::' -BackendPort 8000 -LocalCheckHost '::1' -ConfiguredApiUrl 'https://configured.example/api'
if ($wildcardIpv6Check -ne 'http://[::1]:8000') { throw 'Wildcard IPv6 bind did not use the bracketed LOCAL_CHECK_HOST.' }
$specificHostCheck = Get-LocalBackendCheckBaseUrl -BackendHost 'backend.internal' -BackendPort 8000 -LocalCheckHost '127.0.0.1' -ConfiguredApiUrl 'https://configured.example/api/'
if ($specificHostCheck -ne 'https://configured.example/api') { throw 'A specific backend host changed the configured API check URL behavior.' }
$specificHostDefault = Get-LocalBackendCheckBaseUrl -BackendHost '127.0.0.1' -BackendPort 8000 -LocalCheckHost '' -ConfiguredApiUrl ''
if ($specificHostDefault -ne 'http://127.0.0.1:8000') { throw 'A specific backend host changed the default check URL behavior.' }
Write-Output 'PASS: wildcard backend health checks use LOCAL_CHECK_HOST; specific-host behavior is preserved.'
