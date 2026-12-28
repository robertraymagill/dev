param([int]$Port = 4200)

$workspace = Split-Path -Parent $PSScriptRoot
$port = $Port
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
$node = Join-Path $nodeDirectory 'node.exe'
$angularCli = Join-Path $workspace 'node_modules\@angular\cli\bin\ng.js'
if (-not (Test-Path $node)) {
    throw "Node.js was not found at $node."
}

if (-not (Test-Path $angularCli)) {
    throw "Angular CLI was not found at $angularCli. Run npm install in the workspace."
}

$logName = "angular-dev-server-$PID"
$stdout = Join-Path $env:TEMP "$logName.out.log"
$stderr = Join-Path $env:TEMP "$logName.err.log"
$arguments = @(
    "`"$angularCli`"",
    'serve',
    '--proxy-config',
    'client/proxy.conf.json',
    '--port',
    "$port"
)
$process = Start-Process -FilePath $node -ArgumentList $arguments -WorkingDirectory $workspace `
    -RedirectStandardOutput $stdout -RedirectStandardError $stderr -WindowStyle Hidden -PassThru
Write-Output "Started Angular dev server (PID $($process.Id)); waiting for http://localhost:$port"

$deadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 1

    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($listener) {
        $server = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
        if ($null -eq $server -or $server.CommandLine -notmatch '@angular[\\/]cli[\\/]bin[\\/]ng\.js.*\sserve') {
            throw "Port $port was taken by PID $($listener.OwningProcess), not the Angular dev server."
        }

        try {
            $response = Invoke-WebRequest -Uri "http://localhost:$port" -UseBasicParsing -TimeoutSec 3
            if ([int]$response.StatusCode -eq 200) {
                Write-Output "Angular dev server is ready at http://localhost:$port"
                exit 0
            }
        } catch {
            # Keep waiting while Angular finishes compiling.
        }
    }

    $process.Refresh()
    if ($process.HasExited) {
        break
    }
}

$details = @()
if (Test-Path $stdout) {
    $details += Get-Content $stdout -Tail 30
}
if (Test-Path $stderr) {
    $details += Get-Content $stderr -Tail 30
}
$message = "Angular did not become ready at http://localhost:$port."
if ($details.Count -gt 0) {
    $message += "`n" + ($details -join "`n")
}
throw $message
