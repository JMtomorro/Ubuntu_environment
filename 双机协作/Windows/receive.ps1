# This block only runs as the SSH account in its logged-in desktop, with limited run level.
$worker = {
    param($id,$action)
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $root = Join-Path $env:LOCALAPPDATA ('ClipWin-' + $id)
    $utf8 = [Text.UTF8Encoding]::new($false)
    $state = 'CW_WORKER'
    $archive = $null
    $fs = $null
    $image = $null
    try {
        $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
        if ($session -le 0) { throw 'CW_DESKTOP' }
        Add-Type -AssemblyName System.IO.Compression
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $fs = [IO.File]::Open((Join-Path $root 'payload.tmp'), 'CreateNew','Write','None')
        $archive = [IO.Compression.ZipArchive]::new($fs, 'Create', $true, $utf8)
        $level = [IO.Compression.CompressionLevel]::Fastest
        function Write-Bytes([string]$name,[byte[]]$value) {
            $entry = $archive.CreateEntry($name,$level)
            $stream = $entry.Open()
            try { $stream.Write($value,0,$value.Length) } finally { $stream.Dispose() }
        }
        $stats = @{ count = 0; bytes = [long]0 }
        function Add-ItemToClip([string]$source,[string]$entryName) {
            $stats.count++
            if ($stats.count -gt 10000) { throw 'CW_LIMIT' }
            $attr = [IO.File]::GetAttributes($source)
            if ($attr -band [IO.FileAttributes]::ReparsePoint) { throw 'CW_LINK' }
            if ($attr -band [IO.FileAttributes]::Directory) {
                $null = $archive.CreateEntry($entryName + '/')
                foreach ($child in [IO.Directory]::EnumerateFileSystemEntries($source)) {
                    Add-ItemToClip $child ($entryName + '/' + [IO.Path]::GetFileName($child))
                }
            } else {
                $stats.bytes += [IO.FileInfo]::new($source).Length
                if ($stats.bytes -gt 2GB) { throw 'CW_LIMIT' }
                $null = [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,$source,$entryName,$level)
            }
        }
        $kind = ''
        if ($action -eq 'probe') {
            Write-Bytes 'probe' ($utf8.GetBytes('desktop=' + $session))
        } elseif ($action -eq 'sampletext') {
            $kind = 'text'
            $text = 'F11 ' + [char]0x4e2d + [char]0x6587 + [Environment]::NewLine + 'OK'
        } elseif ($action -eq 'sampleimage') {
            $kind = 'image'
            $image = [Drawing.Bitmap]::new(2,1)
            $image.SetPixel(0,0,[Drawing.Color]::Red)
            $image.SetPixel(1,0,[Drawing.Color]::Blue)
        } elseif ($action -eq 'samplefiles') {
            $kind = 'files'
            $dir = Join-Path $root ('F11 ' + [char]0x4e2d + [char]0x6587)
            $null = [IO.Directory]::CreateDirectory((Join-Path $dir 'empty'))
            [IO.File]::WriteAllBytes((Join-Path $dir 'a #.bin'), [byte[]](0,255,13,10))
            $file = Join-Path $root 'test.txt'
            [IO.File]::WriteAllText($file,'hello',$utf8)
            $paths = @($dir,$file)
        } elseif ($action -eq 'read') {
            $state = 'CW_CLIPBOARD'
            for ($i=0; $i -lt 4; $i++) {
                try {
                    $clip = [Windows.Forms.Clipboard]::GetDataObject()
                    if ($null -eq $clip) { throw 'CW_EMPTY' }
                    if ($clip.GetDataPresent('FileDrop')) {
                        $paths = @($clip.GetData('FileDrop'))
                        $kind = 'files'
                    } elseif ($clip.GetDataPresent('Bitmap')) {
                        $image = $clip.GetData('Bitmap')
                        $kind = 'image'
                    } elseif ($clip.GetDataPresent('PNG')) {
                        $png = $clip.GetData('PNG')
                        $image = [Drawing.Image]::FromStream($png)
                        $kind = 'image'
                    } elseif ($clip.GetDataPresent('UnicodeText')) {
                        $text = [string]$clip.GetData('UnicodeText')
                        $kind = 'text'
                    } else { throw 'CW_EMPTY' }
                    break
                } catch [Runtime.InteropServices.ExternalException] {
                    if ($i -eq 3) { throw 'CW_CLIPBOARD' }
                    Start-Sleep -Milliseconds 90
                }
            }
        }
        if ($kind -eq 'text') {
            if ([string]::IsNullOrEmpty($text)) { throw 'CW_EMPTY' }
            if ($utf8.GetByteCount($text) -gt 32MB) { throw 'CW_LIMIT' }
            Write-Bytes 'text.utf8' ($utf8.GetBytes($text))
        } elseif ($kind -eq 'image') {
            if ($null -eq $image) { throw 'CW_CLIPBOARD' }
            if ([long]$image.Width * $image.Height -gt 64000000) { throw 'CW_LIMIT' }
            $mem = [IO.MemoryStream]::new()
            try {
                $image.Save($mem,[Drawing.Imaging.ImageFormat]::Png)
                if ($mem.Length -gt 128MB) { throw 'CW_LIMIT' }
                Write-Bytes 'image.png' ($mem.ToArray())
            } finally { $mem.Dispose() }
        } elseif ($kind -eq 'files') {
            $state = 'CW_FILES'
            if (!$paths.Count) { throw 'CW_EMPTY' }
            $names = @{}
            foreach ($raw in $paths) {
                if ($raw -notmatch '^[A-Za-z]:\\' -or $raw.Substring(2).Contains(':')) { throw 'CW_LINK' }
                $full = [IO.Path]::GetFullPath($raw).TrimEnd('\')
                if ($full.Length -le 3 -or [IO.DriveInfo]::new($full.Substring(0,1)).DriveType -notin @('Fixed','Removable')) { throw 'CW_LINK' }
                $leaf = [IO.Path]::GetFileName($full)
                if ($names.ContainsKey($leaf)) { throw 'CW_DUPLICATE' }
                $names[$leaf] = $true
                $parent = [IO.Directory]::GetParent($full)
                while ($null -ne $parent) {
                    if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'CW_LINK' }
                    $parent = $parent.Parent
                }
                Add-ItemToClip $full ('files/' + $leaf)
            }
        }
        $archive.Dispose()
        $fs.Dispose()
        $state = 'OK'
    } catch {
        if ($_.Exception.Message -match '^CW_[A-Z_]+$') { $state = $_.Exception.Message }
    } finally {
        if ($null -ne $image) { $image.Dispose() }
        if ($null -ne $archive) { $archive.Dispose() }
        if ($null -ne $fs) { $fs.Dispose() }
        $statusPath = Join-Path $root 'result'
        [IO.File]::WriteAllText($statusPath,$state,$utf8)
        [IO.File]::Move($statusPath,($statusPath + '.done'))
    }
}
