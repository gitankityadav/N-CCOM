function Set-LocalPostgresConfig {
    param(
        [Parameter(Mandatory=$true)][string]$ConfigPath,
        [Parameter(Mandatory=$true)][string]$ListenAddresses,
        [Parameter(Mandatory=$true)][ValidateRange(1, 65535)][int]$Port
    )

    if ($ListenAddresses -match '[\r\n]') { throw 'DB_HOST must be a single-line PostgreSQL listen address.' }
    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "The managed PostgreSQL configuration file is missing: $ConfigPath"
    }

    $original = [IO.File]::ReadAllText($ConfigPath)
    $newline = if ($original.Contains("`r`n")) { "`r`n" } else { "`n" }
    $lines = [System.Collections.Generic.List[string]]::new()
    foreach ($line in [regex]::Split($original, "\r\n|\n|\r")) { $lines.Add($line) }

    function Get-PostgresInlineComment([string]$Line) {
        $singleQuoted = $false
        $doubleQuoted = $false
        for ($position = 0; $position -lt $Line.Length; $position++) {
            $character = $Line[$position]
            if ($character -eq "'" -and -not $doubleQuoted) {
                if ($singleQuoted -and $position + 1 -lt $Line.Length -and $Line[$position + 1] -eq "'") {
                    $position++
                    continue
                }
                $singleQuoted = -not $singleQuoted
            } elseif ($character -eq '"' -and -not $singleQuoted) {
                $doubleQuoted = -not $doubleQuoted
            } elseif ($character -eq '#' -and -not $singleQuoted -and -not $doubleQuoted) {
                $commentStart = $position
                while ($commentStart -gt 0 -and [char]::IsWhiteSpace($Line[$commentStart - 1])) { $commentStart-- }
                return $Line.Substring($commentStart)
            }
        }
        return ''
    }

    # Replace every active assignment and remove the block this helper wrote
    # previously. Keep inline comments attached to assignments and the managed
    # block at EOF so the final settings take precedence over includes.
    $filtered = [System.Collections.Generic.List[string]]::new()
    $managedListenComment = ''
    $managedPortComment = ''
    for ($index = 0; $index -lt $lines.Count; $index++) {
        if ($lines[$index] -eq '# Care Compass managed local PostgreSQL settings') {
            $isManagedBlock = $index + 2 -lt $lines.Count -and
                $lines[$index + 1] -match '^\s*listen_addresses\s*=' -and
                $lines[$index + 2] -match '^\s*port\s*='
            if ($isManagedBlock) {
                $managedListenComment = Get-PostgresInlineComment $lines[$index + 1]
                $managedPortComment = Get-PostgresInlineComment $lines[$index + 2]
                $index += 2
                continue
            }
        }
        if ($lines[$index] -match '^\s*(listen_addresses|port)\s*=') {
            $inlineComment = Get-PostgresInlineComment $lines[$index]
            if ($Matches[1] -ieq 'listen_addresses') {
                $filtered.Add("listen_addresses = '$($ListenAddresses.Replace("'", "''"))'$inlineComment")
            } else {
                $filtered.Add("port = $Port$inlineComment")
            }
        } else {
            $filtered.Add($lines[$index])
        }
    }

    while ($filtered.Count -gt 0 -and [string]::IsNullOrEmpty($filtered[$filtered.Count - 1])) {
        $filtered.RemoveAt($filtered.Count - 1)
    }
    $filtered.Add('# Care Compass managed local PostgreSQL settings')
    $filtered.Add("listen_addresses = '$($ListenAddresses.Replace("'", "''"))'$managedListenComment")
    $filtered.Add("port = $Port$managedPortComment")

    $updated = [string]::Join($newline, $filtered) + $newline
    if ($updated -ceq $original) { return $false }

    $temporaryPath = "$ConfigPath.care-compass-tmp"
    try {
        [IO.File]::WriteAllText($temporaryPath, $updated, [Text.UTF8Encoding]::new($false))
        Move-Item -LiteralPath $temporaryPath -Destination $ConfigPath -Force
    } finally {
        Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue
    }
    return $true
}
