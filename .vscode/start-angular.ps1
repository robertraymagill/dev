$port = 4200
$listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1

if ($listener) {
    $server = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
    if ($null -eq $server -or $server.CommandLine -notmatch '@angular[\\/]cli[\\/]bin[\\/]ng\.js.*\sserve') {
        throw "Port $port is occupied by PID $($listener.OwningProcess), but it is not the Angular dev server."
    }

    Write-Output "Angular dev server already running at http://localhost:$port"
    exit 0
}

$nodeDirectory = Join-Path $env:ProgramFiles 'nodejs'
$npm = Join-Path $nodeDirectory 'npm.cmd'
if (-not (Test-Path $npm)) {
    throw "npm was not found at $npm."
}

$env:PATH = "$nodeDirectory;$env:PATH"
& $npm start -- --port $port --strictPort
exit $LASTEXITCODE
