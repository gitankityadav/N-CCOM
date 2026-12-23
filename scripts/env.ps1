function Read-RootEnv {
    param([Parameter(Mandatory=$true)][string]$RepositoryRoot)
    $envPath = Join-Path $RepositoryRoot '.env'
    if (-not (Test-Path -LiteralPath $envPath)) {
        throw "Root .env is missing. Copy .env.example to .env and configure required values."
    }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $envPath) {
        if ($line -match '^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $value = $Matches[2]
            if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
                $value = $value.Substring(1, $value.Length - 2)
            } else {
                # Match dotenv: an unquoted # starts an inline comment even
                # when it is not preceded by whitespace.
                $value = ($value -replace '#.*$', '').Trim()
            }
            $values[$Matches[1]] = $value
        }
    }
    return $values
}

function Require-RootValue {
    param([hashtable]$Values, [string]$Name)
    if (-not $Values.ContainsKey($Name) -or [string]::IsNullOrWhiteSpace([string]$Values[$Name])) {
        throw "Missing required environment variable in root .env: $Name"
    }
    if ([string]$Values[$Name] -like 'replace-with-*') {
        throw "$Name still contains the .env.example placeholder; set a local value in root .env."
    }
    return [string]$Values[$Name]
}

function Import-RootEnv {
    param([hashtable]$Values)
    foreach ($name in $Values.Keys) { [Environment]::SetEnvironmentVariable($name, [string]$Values[$name], 'Process') }
}

function New-ConfiguredDatabaseUrl {
    param(
        [Parameter(Mandatory=$true)][string]$DatabaseHost,
        [Parameter(Mandatory=$true)][int]$DatabasePort,
        [Parameter(Mandatory=$true)][string]$DatabaseName,
        [Parameter(Mandatory=$true)][string]$DatabaseUser,
        [Parameter(Mandatory=$true)][string]$DatabasePassword
    )

    $parsedAddress = $null
    $isIpv6 = [Net.IPAddress]::TryParse($DatabaseHost, [ref]$parsedAddress) -and
        $parsedAddress.AddressFamily -eq [Net.Sockets.AddressFamily]::InterNetworkV6
    $urlHost = if ($isIpv6) { "[$DatabaseHost]" } else { $DatabaseHost }
    return "postgresql://$([Uri]::EscapeDataString($DatabaseUser)):$([Uri]::EscapeDataString($DatabasePassword))@${urlHost}:$DatabasePort/$([Uri]::EscapeDataString($DatabaseName))"
}

function Get-FailedLocalServiceChecks {
    param([Parameter(Mandatory=$true)]$Status)

    $failedChecks = [System.Collections.Generic.List[string]]::new()
    if (-not $Status.Database) { $failedChecks.Add('Database') }
    if (-not $Status.Backend) { $failedChecks.Add('Backend') }
    if (-not $Status.Frontend) { $failedChecks.Add('Frontend') }
    if (-not $Status.Simulator) { $failedChecks.Add('Patient simulator') }
    return $failedChecks.ToArray()
}

function Get-LocalBackendCheckBaseUrl {
    param(
        [Parameter(Mandatory=$true)][string]$BackendHost,
        [Parameter(Mandatory=$true)][int]$BackendPort,
        [string]$LocalCheckHost,
        [string]$ConfiguredApiUrl
    )

    if ($BackendHost -in @('0.0.0.0', '::')) {
        if ([string]::IsNullOrWhiteSpace($LocalCheckHost)) {
            throw 'LOCAL_CHECK_HOST is required to check a wildcard-bound backend locally.'
        }
        $checkHost = $LocalCheckHost
    } elseif (-not [string]::IsNullOrWhiteSpace($ConfiguredApiUrl)) {
        return $ConfiguredApiUrl.TrimEnd('/')
    } else {
        $checkHost = $BackendHost
    }

    $parsedAddress = $null
    $isIpv6 = [Net.IPAddress]::TryParse($checkHost, [ref]$parsedAddress) -and
        $parsedAddress.AddressFamily -eq [Net.Sockets.AddressFamily]::InterNetworkV6
    $urlHost = if ($isIpv6) { "[$checkHost]" } else { $checkHost }
    return "http://${urlHost}:$BackendPort"
}
