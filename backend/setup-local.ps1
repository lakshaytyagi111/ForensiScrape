# Prepares ForensiScrape on this computer. start.cmd runs it when needed; it can also be run by itself:
#   powershell -ExecutionPolicy Bypass -File setup-local.ps1
# Safe to run again at any time, also after it was interrupted. It never replaces an existing database or .env.
# Everything it downloads goes to .local, .venv and the frontend's node_modules. It needs no administrator rights.
# The MariaDB and Tor files named in local-common.ps1 can be put into .local\downloads by hand; they are checked too.
param(
    [string]$Frontend,
    [string]$Tor,               # a Tor program of your own, instead of downloading one
    [int]$DatabasePort, [int]$TorPort, [int]$BackendPort, [int]$FrontendPort
)
. "$PSScriptRoot\local-common.ps1"
$new = "$local\setup"           # the database is made here and moved when it is complete

function Install-WithConsent($what, $package, $scope, $site) {
    $command = "winget install --exact --source winget --id $package$scope"
    Write-Host "`n$what is missing. It can be installed now with:`n    $command"
    if ($package -like '*Node*') { Write-Host '    Windows will ask for permission, because Node.js is installed for all users.' }
    $answer = ''
    if (Get-Command winget.exe -ErrorAction SilentlyContinue) { try { $answer = Read-Host 'Install it? Type y for yes' } catch { } }
    if ($answer -notin 'y', 'yes') { throw "$what is missing. Install it from $site, then start again" }
    & cmd.exe /d /c $command; Assert-Worked "Installing $what"
    # This window still has the old search path
    $env:Path = (@($env:Path) + ('Machine', 'User' | ForEach-Object { [Environment]::GetEnvironmentVariable('Path', $_) })) -join ';'
}

function Find-Python {
    # Each one is tested: "python" can also be a link to the Microsoft Store, or another version
    $candidates = @(foreach ($version in '3.13', '3.11') {
        "py.exe|-$version"
        "$env:LOCALAPPDATA\Programs\Python\Python$($version.Replace('.', ''))\python.exe|"
    })
    $candidates += Get-Command python.exe -All -ErrorAction SilentlyContinue | Where-Object Source -notlike '*\WindowsApps\*' | ForEach-Object { "$($_.Source)|" }
    $test = 'import sys; print(sys.executable if sys.version_info[:2] in ((3, 13), (3, 11)) and sys.maxsize > 2**32 else str())'
    $before = [Console]::OutputEncoding
    $ErrorActionPreference = 'Continue'  # in this function: a message on the error stream is no failure
    [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
    try {
        foreach ($candidate in $candidates) {
            $exe, $option = $candidate.Split('|')
            if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
            $found = if ($option) { & $exe $option -c $test 2>$null } else { & $exe -c $test 2>$null }
            if ($LASTEXITCODE -eq 0 -and $found) { return "$found".Trim() }
        }
    } finally { [Console]::OutputEncoding = $before }
}

function Test-PythonEnvironment {
    $ErrorActionPreference = 'Continue'
    & $python -m pip --version 2>$null | Out-Null
    $LASTEXITCODE -eq 0
}

function Test-Node {
    if (-not (Get-Command node.exe -ErrorAction SilentlyContinue) -or -not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { return $false }
    [version]((& node.exe --version) -replace '^v|-.*$') -ge [version]'22.12'
}

function Assert-Folder($folder, $longest) {
    Assert-FolderName $folder
    if ($folder.StartsWith('\\')) { throw "This folder is on a network drive: $folder. Move it to a drive of this computer" }
    if ($folder.Length + $longest -gt 259) { throw "The folder path is too long by $($folder.Length + $longest - 259) characters: $folder. Move it nearer to the drive, for example to C:\ForensiScrape" }
    if ($env:OneDrive -and "$folder\".StartsWith("$env:OneDrive\", 'OrdinalIgnoreCase')) {
        Write-Host "Warning: this folder is in OneDrive, which would copy the database to the cloud and can damage it. Better move it out: $folder" -ForegroundColor Yellow
    }
}

function Install-Package($package, $target, $proof) {
    # Nothing appears under its final name before it is complete and checked
    $downloads = "$local\downloads"
    New-Item -ItemType Directory -Force $downloads | Out-Null
    $file = "$downloads\$($package.File)"
    $fetch = -not (Test-Path $file)
    $checked = if ($fetch) { "$file.part" } else { $file }
    Push-Location $downloads  # short names: these programs cannot read every character in a path
    try {
        if ($fetch) {
            Write-Host "Downloading $($package.Name)"
            & "$env:SystemRoot\System32\curl.exe" --fail --location --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 30 `
                --progress-bar --output "$($package.File).part" $package.Url
            if ($LASTEXITCODE -ne 0) { throw "Downloading $($package.Name) failed. Check the internet connection and start again, or save $($package.Url) in $downloads yourself" }
        } else { Write-Host "Using the downloaded $($package.File)" }
        $hash = (Get-FileHash $checked -Algorithm SHA256).Hash
        if ($hash -ne $package.Sha256) {
            if ($fetch) { Remove-Item $checked }
            $advice = if ($fetch) { 'Start again to download it once more. If this repeats, do not trust the connection' } else { "Delete $file and start again" }
            throw "$($package.Name) is not the expected file, so it was not used. It may be damaged or changed.`n  Expected $($package.Sha256)`n  Found    $($hash.ToLower())`n  $advice"
        }
        if ($fetch) { Move-Item $checked $file }
        Write-Host "Unpacking $($package.Name)"
        if (Test-Path 'unpacked') { Remove-Item 'unpacked' -Recurse -Force }
        New-Item -ItemType Directory 'unpacked' | Out-Null
        # include holds only files for programmers, with very long names
        & "$env:SystemRoot\System32\tar.exe" -xf $package.File -C unpacked --exclude '*/include'; Assert-Worked "Unpacking $($package.Name)"
        $inner = Get-ChildItem 'unpacked' -Recurse -Filter (Split-Path $proof -Leaf) | Where-Object { $_.FullName.EndsWith("\$proof") } | Select-Object -First 1
        if (-not $inner) { throw "$($package.Name) has no $proof" }
        $top = $inner.FullName.Substring(0, $inner.FullName.Length - $proof.Length - 1)
        if (Test-Path $target) { Remove-Item $target -Recurse -Force }
        # A virus scanner may still hold the new files for a moment
        for ($try = 1; ; $try++) { try { Move-Item $top $target; break } catch { if ($try -eq 10) { throw }; Start-Sleep 1 } }
    } finally {
        if (Test-Path 'unpacked') { Remove-Item 'unpacked' -Recurse -Force -ErrorAction SilentlyContinue }
        Pop-Location
    }
}

function New-Secret { $value = & $python -c 'import secrets; print(secrets.token_hex(32))'; Assert-Worked 'Creating a password'; $value }

function Complete-Database {
    # Can be repeated if it is interrupted. .env comes last
    foreach ($move in @("$new\db-root-password.txt", $rootPasswordFile), @("$new\data", "$local\data"), @("$new\env", $settings)) {
        if (Test-Path $move[0]) {
            if (Test-Path $move[1]) { throw "Cannot finish the setup: $($move[1]) exists already. Move it away and start again" }
            Move-Item $move[0] $move[1]
        }
    }
    Remove-Item $new -Recurse -Force
}

function New-Database {
    Write-Host 'Creating the database'
    New-Item -ItemType Directory $new | Out-Null
    $rootPassword, $password, $secret, $master, $salt = 1..5 | ForEach-Object { New-Secret }
    & "$bin\mariadb-install-db.exe" "--datadir=$new\data" | Out-Null; Assert-Worked 'Creating the database'
    # The server runs this file before it accepts connections. Other programs could read a command line
    [IO.File]::WriteAllText("$new\init.sql", @"
DELETE FROM mysql.global_priv WHERE User = 'root' AND Host NOT IN ('localhost', '127.0.0.1', '::1');
FLUSH PRIVILEGES;
ALTER USER 'root'@'localhost' IDENTIFIED BY '$rootPassword', 'root'@'127.0.0.1' IDENTIFIED BY '$rootPassword', 'root'@'::1' IDENTIFIED BY '$rootPassword';
CREATE DATABASE forensiscrape CHARACTER SET utf8mb4;
CREATE USER 'forensiscrape'@'localhost' IDENTIFIED BY '$password', 'forensiscrape'@'127.0.0.1' IDENTIFIED BY '$password';
GRANT ALL ON forensiscrape.* TO 'forensiscrape'@'localhost', 'forensiscrape'@'127.0.0.1';
"@)
    $database = Start-Process "$bin\mariadbd.exe" ("--no-defaults `"--datadir=$new\data`" `"--init-file=$new\init.sql`" --port=$DatabasePort --bind-address=127.0.0.1 " +
        '--max-allowed-packet=64M --console') -PassThru -WindowStyle Hidden -RedirectStandardOutput "$local\logs\setup.log" -RedirectStandardError "$local\logs\setup.err.log"
    $null = $database.Handle
    Save-Part 'setup' $database 'mariadbd.exe'
    try {
        $listening = $false
        for ($i = 0; $i -lt 60 -and -not $listening -and -not $database.HasExited; $i++) {
            Start-Sleep 1
            $listening = [bool](Get-NetTCPConnection -State Listen -OwningProcess $database.Id -LocalPort $DatabasePort -ErrorAction SilentlyContinue)
        }
        if (-not $listening) { throw "The new database does not start. See $local\logs\setup.err.log" }
        $connect = '--no-defaults', '--skip-ssl-verify-server-cert', '-h', '127.0.0.1', '-P', $DatabasePort
        $env:MYSQL_PWD = $password
        & "$bin\mariadb.exe" @connect -u forensiscrape -e 'SELECT 1' forensiscrape | Out-Null; Assert-Worked 'Testing the new database'
        $env:MYSQL_PWD = $rootPassword
        $open = & "$bin\mariadb.exe" @connect -u root -N -e "SELECT COUNT(*) FROM mysql.user WHERE authentication_string = '' AND is_role = 'N' AND User <> 'mariadb.sys'"
        Assert-Worked 'Testing the new database'
        if ("$open".Trim() -ne '0') { throw 'The new database has an account without a password, so it was not used' }
        & "$bin\mariadb-admin.exe" @connect -u root shutdown; Assert-Worked 'Stopping the database'
        if (-not $database.WaitForExit(60000)) { throw 'The new database does not stop' }
    } finally {
        Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue
        if (-not $database.HasExited) { Stop-Process -Id $database.Id -Force; $null = $database.WaitForExit(10000) }
        Remove-Item $runFile, "$new\init.sql" -ErrorAction SilentlyContinue
    }
    [IO.File]::WriteAllText("$new\db-root-password.txt", $rootPassword)
    [IO.File]::WriteAllText("$new\env", @"
# Created by setup-local.ps1. Keep it private: it holds the passwords of this installation.
DB_CHARSET=utf8mb4
DB_NAME=forensiscrape
DB_HOST=127.0.0.1
DB_PORT=$DatabasePort
DB_USER=forensiscrape
DB_PASSWORD=$password
SECRET_KEY=$secret
FLASK_ENV=development
TOR_SOCKS_HOST=127.0.0.1
TOR_SOCKS_PORT=$TorPort
BACKEND_PORT=$BackendPort
FRONTEND_PORT=$FrontendPort
ALLOWED_ORIGINS=http://localhost:$FrontendPort
TRUSTED_PROXIES=0
GENAI_MASTER_KEY=$master
GENAI_SALT=$salt
"@)
    [IO.File]::WriteAllText("$new\complete", '')  # without this file, the next setup throws the folder away
    Complete-Database
}

$lock = $null
try {
    # ---- checks, before anything is installed ----
    # The longest names inside are 112 (.venv) and 116 (node_modules). The rest is room for temporary names and updates
    Assert-Folder $PSScriptRoot 140
    $Frontend = Find-Frontend $Frontend
    Assert-Folder $Frontend 140
    foreach ($tool in 'curl.exe', 'tar.exe') { if (-not (Test-Path "$env:SystemRoot\System32\$tool")) { throw 'Windows 10 version 1803 or newer is needed' } }
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'A 64-bit Windows is needed' }
    $DatabasePort = Get-Setting 'DB_PORT' $DatabasePort 3307
    $TorPort = Get-Setting 'TOR_SOCKS_PORT' $TorPort 9050
    $BackendPort = Get-Setting 'BACKEND_PORT' $BackendPort 5000
    $FrontendPort = Get-Setting 'FRONTEND_PORT' $FrontendPort 5173

    $lock = Enter-Lock
    if (-not $lock) { throw 'ForensiScrape or its setup is already running from this folder. Stop it first with stop.cmd' }
    Stop-Parts  # left behind by a window that was closed

    if (Test-Path "$new\complete") { Complete-Database }
    elseif (Test-Path $new) { Remove-Item $new -Recurse -Force }  # never used, so nothing is lost
    $hasData = Test-Path "$local\data"
    $hasSettings = Test-Path $settings
    if ($hasData -and -not $hasSettings) { throw "There is a database in $local\data but no .env with its password. Restore .env, or move the data folder away to start empty" }
    if ($hasSettings -and -not $hasData) { throw "There is a .env, but no database in $local\data. Restore the database, or move .env away to start empty" }
    if (-not $hasData) { Assert-FreePort $DatabasePort 'the database' 'the parameter -DatabasePort' }

    $needed = if (Test-Path "$bin\mariadbd.exe") { 1GB } else { 2GB }
    $free = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($PSScriptRoot))).AvailableFreeSpace
    if ($free -lt $needed) { throw "Only $([math]::Round($free / 1GB, 1)) GB of disk space is free. At least $($needed / 1GB) GB is needed" }

    # Both programs first, so that all questions come at the beginning
    if (-not (Test-Node)) { Install-WithConsent 'Node.js 22.12 or newer' 'OpenJS.NodeJS.LTS' '' 'https://nodejs.org' }
    if (-not (Test-Node)) { throw 'Node.js is still not found. Close this window and start again' }
    $works = $false
    if (Test-Path $python) { $works = Test-PythonEnvironment }
    if (-not $works) {
        $base = Find-Python
        if (-not $base) { Install-WithConsent 'Python 3.13' 'Python.Python.3.13' ' --scope user' 'https://www.python.org/downloads/'; $base = Find-Python }
        if (-not $base) { throw 'Python 3.13 is still not found. Close this window and start again' }
    }

    # ---- packages ----
    New-Item -ItemType Directory -Force "$local\logs", "$local\tor" | Out-Null
    if (-not (Test-Path "$bin\mariadbd.exe")) { Install-Package $packages.mariadb "$local\mariadb" 'bin\mariadbd.exe' }
    # Our Tor is replaced when this script names a newer one. The database program is not: that needs a backup first
    $bundle = "$local\tor-bundle"
    $have = if (Test-Path "$bundle\version.txt") { [IO.File]::ReadAllText("$bundle\version.txt") }
    if (-not $Tor -and $have -ne $packages.tor.File -and ($have -or -not $hasData -or -not (Find-Tor))) {
        Install-Package $packages.tor $bundle 'tor\tor.exe'
        [IO.File]::WriteAllText("$bundle\version.txt", $packages.tor.File)
    }
    if (-not $works) {
        Write-Host "Creating the Python environment with $base"
        & $base -m venv --clear "$PSScriptRoot\.venv"; Assert-Worked 'Creating the Python environment'
    }
    $installed = Get-Installed
    $requirements, $lockfile = (Get-Hash "$PSScriptRoot\requirements.txt"), (Get-Hash "$Frontend\package-lock.json")
    if (-not $works -or $installed.requirements -ne $requirements) {
        Write-Host 'Installing Python packages'
        & $python -m pip install --quiet --disable-pip-version-check -r "$PSScriptRoot\requirements.txt"; Assert-Worked 'Installing Python packages'
    }
    if (-not (Test-Path "$Frontend\node_modules\vite\bin\vite.js") -or $installed.frontend -ne $lockfile) {
        Write-Host 'Installing frontend packages'
        Push-Location $Frontend
        try { & npm.cmd ci --no-audit --no-fund; Assert-Worked 'Installing frontend packages' } finally { Pop-Location }
    }
    [IO.File]::WriteAllText($setupFile, (ConvertTo-Json @{ requirements = $requirements; frontend = $lockfile }))

    if ($hasData) { Write-Host 'The database and .env exist already and stay as they are' } else { New-Database }
    Write-Host "`nThe setup is complete"
    exit 0
} catch {
    Show-Failure $_
    exit 1
} finally { if ($lock) { $lock.Close() } }
