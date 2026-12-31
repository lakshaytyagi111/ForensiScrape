# Shared by setup-local.ps1 and start-local.ps1. Not for running by itself.
# Keep these scripts in plain ASCII: Windows PowerShell 5.1 misreads other characters.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'  # "py -3.13" must never install Python by itself
$env:PYTHONUTF8 = '1'  # otherwise Python fails when it prints a folder name with, for example, Hindi letters

$local = "$PSScriptRoot\.local"
$bin = "$local\mariadb\bin"
$python = "$PSScriptRoot\.venv\Scripts\python.exe"
$settings = "$PSScriptRoot\.env"
$rootPasswordFile = "$local\db-root-password.txt"
$runFile = "$local\run.json"          # what start-local.ps1 started, so that a later start can stop it
$stopFile = "$local\stop.request"     # asks a running start-local.ps1 to end
$setupFile = "$local\setup.json"      # which package lists were installed

# To update: take the new hash from the publisher's list (sha256sums*.txt) and check that list's .asc signature
$packages = @{
    mariadb = @{
        Name = 'MariaDB 11.4.14'; File = 'mariadb-11.4.14-winx64.zip'
        Url = 'https://archive.mariadb.org/mariadb-11.4.14/winx64-packages/mariadb-11.4.14-winx64.zip'
        Sha256 = '9d9b410eb7b65f6616f29d933d76ee90cf7af4ba179a2d437e0f09f5bf6650df'
    }
    tor = @{
        Name = 'Tor 0.4.9.18 (Expert Bundle 16.0.4)'; File = 'tor-expert-bundle-windows-x86_64-16.0.4.tar.gz'
        Url = 'https://archive.torproject.org/tor-package-archive/torbrowser/16.0.4/tor-expert-bundle-windows-x86_64-16.0.4.tar.gz'
        Sha256 = 'a604c095282582fb7a466a47c945715f0ea148cbe8bbfe71a070970c702dbbd9'
    }
}

function Assert-Worked($step) { if ($LASTEXITCODE -ne 0) { throw "$step failed, see the messages above" } }

function Show-Failure($failure) {
    Write-Host "`nERROR: $($failure.Exception.Message)" -ForegroundColor Red
    # Our own messages are plain texts. Anything else is unexpected, so say where it happened
    if ($failure.CategoryInfo.Reason -ne 'RuntimeException') { Write-Host $failure.InvocationInfo.PositionMessage }
}

function Enter-Lock {
    # Windows releases it when this process ends, however that happens
    New-Item -ItemType Directory -Force $local | Out-Null
    try { [IO.File]::Open("$local\lock", 'OpenOrCreate', 'ReadWrite', 'None') } catch [IO.IOException] { $null }
}

function Assert-FolderName($folder) {
    # Vite cannot work below # ? or %, and PowerShell reads the others as wildcards or separators
    if ($folder -match '[\[\]#?%;`]') { throw "The folder name contains a character that some programs cannot handle ([ ] # ? % ; or ``): $folder. Rename or move it" }
}

function Find-Frontend($path) {
    $place = if ($path) { $path } else { "$(Split-Path $PSScriptRoot)\frontend" }
    if (-not (Test-Path "$place\package.json")) { throw "The frontend is missing: $place. Download the whole project again" }
    (Resolve-Path $place).ProviderPath
}

function Find-Tor($path) {
    if ($path) {
        if (-not (Test-Path $path -PathType Leaf)) { throw "There is no Tor program at $path" }
        return (Resolve-Path $path).ProviderPath
    }
    # Installations from before the bundle use the program of Tor Browser
    foreach ($place in "$local\tor-bundle\tor\tor.exe", "$env:USERPROFILE\Desktop\Tor Browser\Browser\TorBrowser\Tor\tor.exe") {
        if (Test-Path $place) { return $place }
    }
}

function Get-Setting($name, $given, $default) {
    # A parameter wins, then .env, then the usual value
    if ($given) { return $given }
    if (Test-Path $settings) {
        $line = Get-Content $settings | Where-Object { $_ -match "^\s*$name\s*=\s*['`"]?\d+" } | Select-Object -Last 1
        if ($line -match "=\s*['`"]?(\d+)") { return [int]$Matches[1] }
    }
    $default
}

function Get-Hash($file) { if (Test-Path $file) { (Get-FileHash $file -Algorithm SHA256).Hash } else { '' } }

function Get-Installed { if (Test-Path $setupFile) { try { Get-Content $setupFile -Raw | ConvertFrom-Json } catch { } } }

function Get-MissingParts($Frontend, $Tor) {
    # Empty if setup-local.ps1 has nothing to do
    $installed = Get-Installed
    if (-not (Test-Path "$bin\mariadbd.exe")) { 'the database program' }
    if (-not (Test-Path "$local\data") -or -not (Test-Path $settings) -or (Test-Path "$local\setup")) { 'the database' }
    if (-not (Find-Tor $Tor)) { 'Tor' }
    if (-not (Test-Path $python) -or $installed.requirements -ne (Get-Hash "$PSScriptRoot\requirements.txt")) { 'Python packages' }
    if (-not (Test-Path "$Frontend\node_modules\vite\bin\vite.js") -or $installed.frontend -ne (Get-Hash "$Frontend\package-lock.json")) { 'frontend packages' }
}

function Assert-FreePort($port, $what, $setting) {
    $owner = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($owner) {
        $process = Get-Process -Id $owner.OwningProcess -ErrorAction SilentlyContinue
        throw ("Port $port, needed for $what, is used by $($process.ProcessName) (process $($owner.OwningProcess)). " +
            "Close that program, or choose another port with $setting. " +
            'If it is an older ForensiScrape, see "Move an older installation" in frontend\docs\admin\maintenance.md')
    }
    # Windows also reserves ports for itself, which the list above does not show
    $test = New-Object Net.Sockets.TcpListener ([Net.IPAddress]::Loopback), $port
    try { $test.Start() } catch { throw "Windows does not allow port $port, needed for $what. Choose another one with $setting" } finally { $test.Stop() }
}

# ---- processes ----

function Get-Parts { if (Test-Path $runFile) { try { Get-Content $runFile -Raw | ConvertFrom-Json | ForEach-Object { $_ } } catch { } } }

function Save-Part($name, $process, $exe) {
    # Written at once and replaced as a whole: the window can be closed at any moment
    $parts = @(Get-Parts | Where-Object { $_.part -ne $name })
    $parts += [pscustomobject]@{ part = $name; id = $process.Id; name = (Split-Path $exe -Leaf); started = "$($process.StartTime.ToFileTimeUtc())" }
    [IO.File]::WriteAllText("$runFile.new", (ConvertTo-Json $parts))
    Move-Item "$runFile.new" $runFile -Force
}

function Get-RecordedProcess($part) {
    # Windows gives the id of an ended process to another program, so name and start time must match too
    $process = Get-Process -Id $part.id -ErrorAction SilentlyContinue
    try {
        if ($process -and "$($process.ProcessName).exe" -eq $part.name -and "$($process.StartTime.ToFileTimeUtc())" -eq $part.started) {
            $null = $process.Handle  # from here on the id cannot go to another program
            return $process
        }
    } catch { }  # it ended meanwhile, or belongs to someone else
}

function Stop-Parts {
    # The database first and politely, so that no data has to be recovered at the next start
    foreach ($part in @(Get-Parts | Sort-Object { $_.part -ne 'database' })) {
        $process = Get-RecordedProcess $part
        if (-not $process) { continue }
        Write-Host "Stopping $($part.part)"
        $listens = Get-NetTCPConnection -State Listen -OwningProcess $process.Id -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($part.part -eq 'database' -and $listens -and (Test-Path $rootPasswordFile)) {
            $env:MYSQL_PWD = [IO.File]::ReadAllText($rootPasswordFile).Trim()
            try { & "$bin\mariadb-admin.exe" --no-defaults --skip-ssl-verify-server-cert -h 127.0.0.1 -P $listens.LocalPort -u root shutdown } finally { Remove-Item Env:MYSQL_PWD }
            if ($LASTEXITCODE -eq 0) { $null = $process.WaitForExit(60000) }
        }
        if (-not $process.HasExited) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            $null = $process.WaitForExit(10000)
        }
        if (-not $process.HasExited) { throw "The $($part.part) (process $($process.Id)) does not stop" }
    }
    if (Test-Path $runFile) { Remove-Item $runFile }
}
