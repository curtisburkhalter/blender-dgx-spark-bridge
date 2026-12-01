param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9.:-]*$')][string]$SparkHost,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-zA-Z_][a-zA-Z0-9_-]*$')][string]$SparkUser,
    [string]$BlenderPath,
    [string]$IdentityFile
)
$ErrorActionPreference = 'Stop'

try {
    if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
        throw 'Install the Windows OpenSSH Client from Optional Features, then reopen PowerShell.'
    }
    if (-not $BlenderPath) {
        $candidate = Get-ChildItem "$env:ProgramFiles\Blender Foundation\Blender*\blender.exe" -ErrorAction SilentlyContinue |
            Sort-Object { $_.Directory.Name } -Descending | Select-Object -First 1
        if ($candidate) { $BlenderPath = $candidate.FullName }
    }
    if (-not $BlenderPath -or -not (Test-Path -LiteralPath $BlenderPath)) {
        throw 'Blender was not found. Supply -BlenderPath "C:\path\to\blender.exe". Blender 4.3 or newer is required.'
    }
    foreach ($port in @(8081, 9876)) {
        if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
            throw "Local port $port is already in use. Close the previous demo launcher/Blender instance before restarting."
        }
    }
    $sshArgs = @('-o', 'ConnectTimeout=10')
    if ($IdentityFile) { $sshArgs += @('-i', $IdentityFile) }
    $destination = "$SparkUser@$SparkHost"
    Write-Host 'Connecting to Spark. Verify the SSH host fingerprint on first use.'
    $tokenOutput = & ssh @sshArgs $destination 'cat ~/.config/spark-blender-demo/bridge-token'
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the bridge token. Run ./start.sh --prepare on Spark, and verify SSH access.' }
    $token = ($tokenOutput -join "`n").Trim()
    if ($token -notmatch '^[A-Za-z0-9_-]{43}$') { throw 'Spark returned an invalid bridge token. Check the SSH login and private token file.' }

    $env:BLENDER_BRIDGE_TOKEN = $token
    $bridge = Join-Path $PSScriptRoot 'blender_bridge.py'
    # A new factory-startup instance protects any existing Blender work session.
    $blenderProcess = Start-Process -FilePath $BlenderPath -ArgumentList @('--factory-startup', '--python', "`"$bridge`"") -PassThru
    Remove-Item Env:BLENDER_BRIDGE_TOKEN
    $token = $null
    $tokenOutput = $null
    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($blenderProcess.HasExited) { throw 'Blender exited before its bridge became ready. Open Blender Window > Toggle System Console for errors.' }
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:9876/health' -TimeoutSec 2
            if ($health.ok) { $ready = $true; break }
        } catch {
            if ($attempt -eq 59) { throw "Blender bridge did not become ready: $($_.Exception.Message)" }
        }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'Blender opened but its bridge did not respond. Check the Blender system console.' }
    Write-Host ''
    Write-Host 'Blender is ready. Opening encrypted connections to Spark.'
    Write-Host 'Open http://localhost:8081 in your browser, then click Build scene.'
    Write-Host 'Keep this terminal open. Ctrl+C disconnects the demo; Blender stays open.'
    & ssh @sshArgs -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 `
        -L '127.0.0.1:8081:127.0.0.1:8081' -R '127.0.0.1:9876:127.0.0.1:9876' $destination
    if ($LASTEXITCODE -ne 0) { throw 'SSH disconnected or a tunnel port is in use. Check the connection. Do not rerun an edit until you inspect Blender.' }
} catch {
    Write-Host "`nStartup stopped: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'If a demo Blender instance is open, save your work and close it before running the launcher again.'
    exit 1
} finally {
    if (Test-Path Env:BLENDER_BRIDGE_TOKEN) { Remove-Item Env:BLENDER_BRIDGE_TOKEN }
}
