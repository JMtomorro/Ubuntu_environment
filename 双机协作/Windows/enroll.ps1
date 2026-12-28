# Run once, over an already verified, user-authenticated SSH connection.
param($config)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ip = ($env:SSH_CONNECTION -split ' ')[0]
$account = [Security.Principal.WindowsIdentity]::GetCurrent()
$admin = [Security.Principal.WindowsPrincipal]::new($account).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (!$admin -or $ip -ne $config.ip -or $env:COMPUTERNAME -ine $config.computer) { throw 'CW_HOST' }
if ($config.id -cnotmatch '^[0-9a-f]{16}$' -or $config.pub -cnotmatch '^ssh-ed25519 [a-zA-Z0-9+/=]+$') { throw 'CW_KEY' }
if ($env:ProgramData -ine 'C:\ProgramData') { throw 'CW_PATH' }
$base = Join-Path $env:ProgramData 'ssh'
$keys = Join-Path $base 'administrators_authorized_keys'
$folder = Join-Path $base ('ClipWin-' + $config.id)
$marker = 'clipwin-' + $config.id
$utf8 = [Text.UTF8Encoding]::new($false)
$created = $false
$createdKeys = $false
function Lock-Item([string]$path,[bool]$directory) {
    $perms = if ($directory) { '(OI)(CI)F' } else { 'F' }
    $null = & "$env:SystemRoot\System32\icacls.exe" $path '/inheritance:r' '/grant:r' ("*S-1-5-18:" + $perms) ("*S-1-5-32-544:" + $perms)
    if ($LASTEXITCODE -ne 0) { throw 'CW_ACL' }
}
if (Test-Path -LiteralPath $keys) {
    if ([IO.File]::GetAttributes($keys) -band [IO.FileAttributes]::ReparsePoint) { throw 'CW_PATH' }
    $old = [IO.File]::ReadAllText($keys)
    if ($old.Contains($config.pub) -or $old.Contains($marker)) { throw 'CW_DUPLICATE' }
    # Do not modify the ACLs of an existing file.
    $acl = Get-Acl -LiteralPath $keys
    foreach ($ace in $acl.Access) {
        $sid = $ace.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
        if ($ace.AccessControlType -eq 'Allow' -and $sid -notin @('S-1-5-18','S-1-5-32-544')) { throw 'CW_ACL' }
    }
}
try {
    $null = New-Item -ItemType Directory -Path $folder
    $created = $true
    Lock-Item $folder $true
    foreach ($name in @('pull.ps1','push.ps1','bridge.ps1','stdin.ps1')) {
        [IO.File]::WriteAllBytes((Join-Path $folder $name),[Convert]::FromBase64String($config.files.$name))
    }
    $rule = @{ip=$ip;sid=$account.User.Value;computer=$env:COMPUTERNAME} | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $folder 'rule.json'),$rule,$utf8)
    if (!(Test-Path -LiteralPath $keys)) {
        $null = New-Item -ItemType File -Path $keys
        $createdKeys = $true
        Lock-Item $keys $false
    }
    $cmd = 'C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoLogo -NoProfile -NonInteractive -File C:/ProgramData/ssh/ClipWin-' + $config.id + '/bridge.ps1'
    $line = 'restrict,from="' + $ip + '",command="' + $cmd + '" ' + $config.pub + ' ' + $marker
    $nl = [Environment]::NewLine
    if ($old -and !$old.EndsWith([char]10)) { $line = $nl + $line }
    [IO.File]::AppendAllText($keys,($line + $nl),$utf8)
    [Console]::WriteLine('CW_INSTALLED')
} catch {
    if ($createdKeys -and [IO.FileInfo]::new($keys).Length -eq 0) { [IO.File]::Delete($keys) }
    if ($created) { [IO.Directory]::Delete($folder,$true) }
    throw
}
