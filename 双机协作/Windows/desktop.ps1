# The selected worker block is inserted at the marker by the client.
param(
    [ValidateSet('probe','sampletext','sampleimage','samplefiles','read','write','testwrite')]
    [string]$Mode,
    [string]$computer, [IO.Stream]$source, [long]$size, [string]$digest
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:COMPUTERNAME -ine $computer) { [Console]::Error.WriteLine('CW_HOST'); exit 1 }
$upload = $Mode -in @('write','testwrite')
# WORKER
$id = [Guid]::NewGuid().ToString('N')
$jobName = 'ClipWin-' + $id
$root = Join-Path $env:LOCALAPPDATA $jobName
$registered = $false
$created = $false
$running = $null
$exitCode = 1
$state = 'CW_SCHEDULER'
try {
    $null = New-Item -ItemType Directory -Path $root
    $created = $true
    if ($upload) {
        $state = 'CW_STREAM'
        $file = Join-Path $root 'payload.tmp'
        $sink = [IO.File]::Open($file, 'CreateNew','Write','None')
        try {
            $buf = [byte[]]::new(1MB)
            $left = $size
            # Send byte counts only. Stdout is reserved for the final JSON receipt.
            $tick = [Diagnostics.Stopwatch]::StartNew()
            while ($left -gt 0) {
                $got = $source.Read($buf,0,[int][Math]::Min([long]$buf.Length,$left))
                if ($got -le 0) { throw 'CW_STREAM' }
                $sink.Write($buf,0,$got)
                $left -= $got
                if ($left -eq 0 -or $tick.ElapsedMilliseconds -ge 250) {
                    [Console]::Error.WriteLine('CW_RX ' + ($size - $left))
                    $tick.Restart()
                }
            }
        } finally { $sink.Dispose() }
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ine $digest) { throw 'CW_STREAM' }
        $state = 'CW_SCHEDULER'
    }
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $folder = $service.GetFolder('\')
    $def = $service.NewTask(0)
    $def.RegistrationInfo.Description = 'One clipboard request from Ubuntu for the current desktop user.'
    $def.Principal.UserId = $user
    $def.Principal.LogonType = 3
    $def.Principal.RunLevel = 0
    $def.Settings.DisallowStartIfOnBatteries = $false
    $def.Settings.StopIfGoingOnBatteries = $false
    $def.Settings.ExecutionTimeLimit = 'PT5M'
    $launch = $def.Actions.Create(0)
    $launch.Path = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $code = "& {" + $worker.ToString() + "} '$id' '$Mode'"
    $launch.Arguments = '-NoProfile -NonInteractive -NoLogo -STA -WindowStyle Hidden -EncodedCommand ' + [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    $task = $folder.RegisterTaskDefinition($jobName,$def,2,$user,$null,3,$null)
    $registered = $true
    $state = 'CW_DESKTOP'
    $running = $task.Run($null)
    $done = Join-Path $root 'result.done'
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while (![IO.File]::Exists($done)) {
        if ($watch.Elapsed.TotalSeconds -gt 290) { throw 'CW_TIMEOUT' }
        if ($watch.Elapsed.TotalSeconds -gt 4 -and $task.State -notin @(2,4) -and ![IO.File]::Exists($done)) { throw 'CW_DESKTOP' }
        Start-Sleep -Milliseconds 75
    }
    $state = [IO.File]::ReadAllText($done)
    if ($state -ne 'OK') { throw $state }
    $state = 'CW_STREAM'
    $resultFile = if ($upload) { 'ack' } else { 'payload.tmp' }
    $payload = [IO.File]::OpenRead((Join-Path $root $resultFile))
    try {
        $stdout = [Console]::OpenStandardOutput()
        $payload.CopyTo($stdout)
        $stdout.Flush()
    } finally { $payload.Dispose() }
    $exitCode = 0
} catch {
    if ($_.Exception.Message -match '^CW_[A-Z_]+$') { $state = $_.Exception.Message }
    [Console]::Error.WriteLine($state)
} finally {
    if ($registered) {
        if ($null -ne $running -and ![IO.File]::Exists((Join-Path $root 'result.done'))) {
            try { $running.Stop() } catch {}
        }
        try { $folder.DeleteTask($jobName,0) } catch { [Console]::Error.WriteLine('CW_CLEANUP') }
    }
    if ($created) {
        try { [IO.Directory]::Delete($root,$true) } catch { [Console]::Error.WriteLine('CW_CLEANUP') }
    }
}
exit $exitCode
