# Forced command for a single OpenSSH key. No client-supplied command is executed.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$rule = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'rule.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$src = ($env:SSH_CONNECTION -split ' ')[0]
if ($src -ne $rule.ip -or [Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne $rule.sid -or
    $env:COMPUTERNAME -ine $rule.computer) {
    [Console]::Error.WriteLine('CW_HOST')
    exit 1
}
$req = $env:SSH_ORIGINAL_COMMAND
if (!$req -or $req -cnotmatch '\Aclipwin-v1 (read|probe|sampletext|sampleimage|samplefiles|write|testwrite) ([0-9]{1,10}) (-|[a-f0-9]{64})\z') {
    [Console]::Error.WriteLine('CW_DENIED')
    exit 1
}
$mode = $Matches[1]
$size = [long]$Matches[2]
$digest = $Matches[3]
if ($mode -in @('write','testwrite')) {
    if ($size -lt 1 -or $size -gt (2GB + 32MB) -or $digest.Length -ne 64) { exit 2 }
    $file = 'push.ps1'
    . (Join-Path $PSScriptRoot 'stdin.ps1')
    $source = Open-ClipWinInput
} else {
    if ($size -ne 0 -or $digest -ne '-') { exit 2 }
    $file = 'pull.ps1'
    $source = [IO.Stream]::Null
}
try {
    & (Join-Path $PSScriptRoot $file) $mode $rule.computer $source $size $digest
} finally { $source.Dispose() }
exit $LASTEXITCODE
