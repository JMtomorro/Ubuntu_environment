# Run once in the logged-in user's STA. Only 'write' publishes to the real clipboard.
$worker = {
    param($id,$action)
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $root = Join-Path $env:LOCALAPPDATA ('ClipWin-' + $id)
    $utf8 = [Text.UTF8Encoding]::new($false,$true)
    $state = 'CW_WORKER'
    $zip = $null
    $image = $null
    $mem = $null
    $folder = $null
    $part = $null
    $test = $action -eq 'testwrite'
    try {
        if ([Diagnostics.Process]::GetCurrentProcess().SessionId -le 0) { throw 'CW_DESKTOP' }
        if (!$test -and $action -ne 'write') { throw 'CW_WORKER' }
        Add-Type -AssemblyName System.IO.Compression
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $data = [Windows.Forms.DataObject]::new()
        $state = 'CW_STREAM'
        $zip = [IO.Compression.ZipFile]::OpenRead((Join-Path $root 'payload.tmp'))
        $items = $zip.Entries
        $count = 1
        if ($items.Count -eq 1 -and $items[0].FullName -cin @('text.utf8','image.png')) {
            $item = $items[0]
            if ($item.Length -le 0 -or $item.Length -gt 128MB) { throw 'CW_LIMIT' }
            $mem = [IO.MemoryStream]::new()
            $stream = $item.Open()
            try { $stream.CopyTo($mem) } finally { $stream.Dispose() }
            if ($item.Length -ne $mem.Length) { throw 'CW_STREAM' }
            $mem.Position = 0
            if ($item.FullName -ceq 'text.utf8') {
                $kind = 'text'
                if ($mem.Length -gt 32MB) { throw 'CW_LIMIT' }
                $txt = $utf8.GetString($mem.ToArray())
                if ($txt.Contains([char]0)) { throw 'CW_EMPTY' }
                $data.SetText($txt,[Windows.Forms.TextDataFormat]::UnicodeText)
                if ($data.GetText([Windows.Forms.TextDataFormat]::UnicodeText) -cne $txt) { throw 'CW_STREAM' }
                if ($test -and $txt -cne ('towin ' + [char]0x4e2d + [char]0x6587 + [Environment]::NewLine + 'OK')) { throw 'CW_STREAM' }
            } else {
                $kind = 'image'
                $image = [Drawing.Bitmap]::new($mem)
                if ([long]$image.Width * $image.Height -gt 64000000) { throw 'CW_LIMIT' }
                $data.SetImage($image)
                $mem.Position = 0
                $data.SetData('PNG',$false,$mem)
                if (!$data.ContainsImage()) { throw 'CW_STREAM' }
                if ($test -and ($data.GetImage().GetPixel(0,0).R -ne 255 -or $data.GetImage().GetPixel(1,0).B -ne 255)) { throw 'CW_STREAM' }
            }
        } else {
            $kind = 'files'
            $state = 'CW_FILES'
            if (!$items.Count -or $items.Count -gt 10000) { throw 'CW_LIMIT' }
            $inbox = if ($test) { $root } else {
                Join-Path $env:USERPROFILE ('Downloads\' + [char]0x6765 + [char]0x81ea + 'Ubuntu')
            }
            $null = [IO.Directory]::CreateDirectory($inbox)
            $folder = Join-Path $inbox ((Get-Date -Format 'yyyyMMdd-HHmmss-') + $id.Substring(0,10))
            $part = Join-Path $inbox ('.part-' + $id)
            $null = New-Item -ItemType Directory -Path $part
            $roots = [Collections.Specialized.StringCollection]::new()
            $seen = @{}
            $total = [long]0
            foreach ($item in $items) {
                if (!$item.FullName.StartsWith('files/')) { throw 'CW_NAME' }
                $total += $item.Length
                if ($total -gt 2GB) { throw 'CW_LIMIT' }
                $dir = $item.FullName.EndsWith('/')
                $parts = $item.FullName.Substring(6).TrimEnd('/').Split('/')
                foreach ($name in $parts) {
                    if (!$name -or $name -match '[\\:*?"<>|\x00-\x1f]|[. ]$|^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') { throw 'CW_NAME' }
                }
                $rel = $parts -join '\'
                if ($seen.ContainsKey($rel)) { throw 'CW_DUPLICATE' }
                $seen[$rel] = $true
                $dest = [IO.Path]::GetFullPath([IO.Path]::Combine($part,$rel))
                if (!$dest.StartsWith($part+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'CW_NAME' }
                if ($parts.Count -eq 1) {
                    $null = $roots.Add([IO.Path]::Combine($folder,$rel))
                } elseif (!$seen.ContainsKey($parts[0])) { throw 'CW_NAME' }
                if ($dir) {
                    $null = [IO.Directory]::CreateDirectory($dest)
                } else {
                    [IO.Compression.ZipFileExtensions]::ExtractToFile($item,$dest,$false)
                    if ([IO.FileInfo]::new($dest).Length -ne $item.Length) { throw 'CW_STREAM' }
                }
            }
            $count = $roots.Count
            if (!$count) { throw 'CW_EMPTY' }
            [IO.Directory]::Move($part,$folder)
            $part = $null
            $data.SetFileDropList($roots)
            $list = $data.GetFileDropList()
            if ($list.Count -ne $count) { throw 'CW_FILES' }
            foreach ($path in $list) {
                if (!(Test-Path -LiteralPath $path)) { throw 'CW_FILES' }
            }
            if ($test) {
                $sample = Join-Path $folder ('test ' + [char]0x4e2d + [char]0x6587)
                $bytes = [IO.File]::ReadAllBytes((Join-Path $sample 'a #.bin'))
                if ($count -ne 2 -or ($bytes -join ',') -ne '0,255,13,10' -or
                    ![IO.Directory]::Exists((Join-Path $sample 'empty')) -or
                    [IO.File]::ReadAllText((Join-Path $folder 'test.txt')) -cne 'hello') { throw 'CW_FILES' }
            }
        }
        $state = 'CW_CLIPBOARD'
        if (!$test) {
            # Flush OLE data so the clipboard survives this one-shot PowerShell process.
            [Windows.Forms.Clipboard]::SetDataObject($data,$true,10,100)
        }
        $reply = @{kind=$kind;count=$count;directory=$folder;published=(!$test)} | ConvertTo-Json -Compress
        [IO.File]::WriteAllText((Join-Path $root 'ack'),$reply,$utf8)
        $state = 'OK'
    } catch {
        if ($_.Exception.Message -match '^CW_[A-Z_]+$') { $state = $_.Exception.Message }
    } finally {
        if ($null -ne $zip) { $zip.Dispose() }
        if ($null -ne $image) { $image.Dispose() }
        if ($null -ne $mem) { $mem.Dispose() }
        if ($part -and [IO.Directory]::Exists($part)) {
            try { [IO.Directory]::Delete($part,$true) } catch { $state = 'CW_CLEANUP' }
        }
        $statusPath = Join-Path $root 'result'
        [IO.File]::WriteAllText($statusPath,$state,$utf8)
        [IO.File]::Move($statusPath,($statusPath + '.done'))
    }
}
