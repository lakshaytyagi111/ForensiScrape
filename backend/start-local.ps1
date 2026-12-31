# Runs everything on this computer: database, Tor, backend and frontend. Ctrl+C stops it all.
#   powershell -ExecutionPolicy Bypass -File start-local.ps1          or double-click start.cmd, one folder up
#   powershell -ExecutionPolicy Bypass -File start-local.ps1 -Stop    or double-click stop.cmd
# Runs setup-local.ps1 by itself when something is missing or was updated.
# If the window is closed instead, the parts keep running; the next start or -Stop ends them first.
# Settings are in .env. Data and logs are in .local. To start again with an empty database, stop the app and move
# .local\data, .local\db-root-password.txt and .env away TOGETHER: without its passwords the data cannot be opened.
param(
    [string]$Tor,               # a Tor program of your own, such as the one of Tor Browser
    [string]$Frontend,
    [int]$DatabasePort, [int]$TorPort, [int]$BackendPort, [int]$FrontendPort,  # the first setup keeps them in .env
    [switch]$Stop,
    [switch]$OpenBrowser
)
. "$PSScriptRoot\local-common.ps1"
$running = @{}

function Invoke-WhenReady {
    # Runs once, when the backend answers for the first time.
    # The first admin account belongs here, before the browser opens: & $python -m app.make_admin --if-empty
    if ($OpenBrowser) { Start-Process "http://localhost:$FrontendPort" }
}

function Start-Part($name, $exe, $arguments, $folder) {
    Write-Host "Starting $name"
    foreach ($log in "$local\logs\$name.log", "$local\logs\$name.err.log") {
        if (Test-Path $log) { Move-Item $log ($log -replace '\.log$', '.previous.log') -Force }
    }
    $process = Start-Process $exe $arguments -WorkingDirectory $folder -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput "$local\logs\$name.log" -RedirectStandardError "$local\logs\$name.err.log"
    $null = $process.Handle  # keeps the exit code readable
    $running[$name] = $process
    Save-Part $name $process $exe
}

function Start-Tor {
    # Short names, relative to its folder: Tor cannot read every character in a path
    Start-Part 'tor' $Tor "-f torrc --defaults-torrc none --ignore-missing-torrc --DataDirectory data --SocksPort 127.0.0.1:$TorPort" "$local\tor"
}

function Watch-Parts {
    $before, $wasReady = '', $false
    $torWait, $torStarted, $torNext = 5, (Get-Date), $null
    while (-not (Test-Path $stopFile)) {
        foreach ($name in 'database', 'backend', 'frontend') {
            if ($running[$name].HasExited) { throw "The $name stopped unexpectedly. See $local\logs\$name.err.log" }
        }
        # Jobs wait while Tor is away, so a crash of Tor is no reason to stop
        if ($running.tor.HasExited) {
            if (-not $torNext) {
                if ((Get-Date) - $torStarted -gt [timespan]::FromMinutes(10)) { $torWait = 5 }
                Write-Host "$(Get-Date -Format HH:mm:ss)  Tor stopped (code $($running.tor.ExitCode)). Next try in $torWait seconds. See $local\logs\tor.log"
                $torNext, $torWait = (Get-Date).AddSeconds($torWait), [math]::Min($torWait * 2, 60)
            } elseif ((Get-Date) -ge $torNext) {
                Start-Tor
                $torStarted, $torNext = (Get-Date), $null
            }
        }
        $ready = try { Invoke-RestMethod "http://127.0.0.1:$BackendPort/health/ready" -TimeoutSec 5 } catch { }
        $now = if ($ready) { "database: $($ready.database), Tor: $($ready.tor)" } else { 'waiting for the backend and database' }
        if ($now -ne $before) { Write-Host "$(Get-Date -Format HH:mm:ss)  $now"; $before = $now }
        if ($ready -and -not $wasReady) { $wasReady = $true; Invoke-WhenReady }
        Start-Sleep 2
    }
    Write-Host 'Asked to stop'
}

function Stop-Running {
    $lock = Enter-Lock
    if (-not $lock) {
        Write-Host 'Asking the other window to stop'
        [IO.File]::WriteAllText($stopFile, '')
        for ($i = 0; $i -lt 90 -and -not $lock; $i++) { Start-Sleep 1; $lock = Enter-Lock }
        if (-not $lock) { throw 'The other window does not answer. If it is still installing, wait for it or close it, then run stop.cmd again' }
        Write-Host 'Stopped'
    } elseif (Get-Parts) { Stop-Parts; Write-Host 'Stopped' }
    else { Write-Host 'Nothing started from this folder is running' }
    Remove-Item $stopFile -ErrorAction SilentlyContinue
    $lock.Close()
}

$lock = $null
try {
    Assert-FolderName $PSScriptRoot
    if ($Stop) { Stop-Running; exit 0 }

    $Frontend = Find-Frontend $Frontend
    $lock = Enter-Lock
    if (-not $lock) { throw "ForensiScrape is already running in another window: http://localhost:$(Get-Setting 'FRONTEND_PORT' $FrontendPort 5173). To stop it, run stop.cmd" }
    $missing = @(Get-MissingParts $Frontend $Tor)
    if ($missing) {
        Write-Host "Setting up: $($missing -join ', ')"
        $lock.Close(); $lock = $null
        $given = @{ Frontend = $Frontend }
        foreach ($name in 'Tor', 'DatabasePort', 'TorPort', 'BackendPort', 'FrontendPort') { if ($PSBoundParameters[$name]) { $given[$name] = $PSBoundParameters[$name] } }
        & "$PSScriptRoot\setup-local.ps1" @given
        if ($LASTEXITCODE) { exit 1 }
        $lock = Enter-Lock
        if (-not $lock) { throw 'ForensiScrape was started in another window' }
    }
    $DatabasePort = Get-Setting 'DB_PORT' $DatabasePort 3307
    $TorPort = Get-Setting 'TOR_SOCKS_PORT' $TorPort 9050
    $BackendPort = Get-Setting 'BACKEND_PORT' $BackendPort 5000
    $FrontendPort = Get-Setting 'FRONTEND_PORT' $FrontendPort 5173
    $Tor = Find-Tor $Tor
    if ($BackendPort -ne 5000 -and -not ((Select-String "$PSScriptRoot\app\run.py" -Pattern 'BACKEND_PORT' -Quiet) -and (Select-String "$Frontend\vite.config.ts" -Pattern 'DEV_BACKEND_PORT' -Quiet))) {
        throw 'This version of the app only works with the backend on port 5000. Set BACKEND_PORT=5000 in .env'
    }

    Remove-Item $stopFile -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force "$local\logs", "$local\tor" | Out-Null
    Stop-Parts  # left behind by a window that was closed
    Assert-FreePort $DatabasePort 'the database' 'DB_PORT in backend\.env'
    Assert-FreePort $TorPort 'Tor' 'TOR_SOCKS_PORT in backend\.env'
    Assert-FreePort $BackendPort 'the backend' 'BACKEND_PORT in backend\.env'
    Assert-FreePort $FrontendPort 'the web pages' 'FRONTEND_PORT and ALLOWED_ORIGINS in backend\.env'

    # These win over .env, so that a port given as a parameter reaches every part
    $env:DB_PORT, $env:TOR_SOCKS_PORT, $env:BACKEND_PORT, $env:DEV_BACKEND_PORT = $DatabasePort, $TorPort, $BackendPort, $BackendPort
    if ($PSBoundParameters.FrontendPort) { $env:ALLOWED_ORIGINS = "http://localhost:$FrontendPort" }
    $env:PYTHONUNBUFFERED, $env:DEV_LOCAL, $env:DEV_BACKEND_HOST = '1', '1', '127.0.0.1'
    try {
        Start-Part 'database' "$bin\mariadbd.exe" "--no-defaults `"--datadir=$local\data`" --port=$DatabasePort --bind-address=127.0.0.1 --max-allowed-packet=64M --console" $local
        Start-Tor
        Start-Part 'backend' $python '-m app.run' $PSScriptRoot
        Start-Part 'frontend' (Get-Command node.exe).Source "node_modules/vite/bin/vite.js --port $FrontendPort" $Frontend
        Write-Host "`nOpen http://localhost:$FrontendPort   (logs: $local\logs)`nPress Ctrl+C to stop. If you close this window instead, run stop.cmd.`n"
        Watch-Parts
    } finally { Stop-Parts }
} catch {
    Show-Failure $_
    exit 1
} finally { if ($lock) { $lock.Close() } }
