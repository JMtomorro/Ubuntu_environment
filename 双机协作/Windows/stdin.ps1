# Read the binary SSH pipe directly. The .NET Framework ConsoleStream can
# stall partway through a redirected upload on Windows PowerShell 5.1.
function Open-ClipWinInput {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class ClipWinInput {
    [DllImport("kernel32.dll", SetLastError=true)]
    public static extern IntPtr GetStdHandle(int nStdHandle);
}
'@
    # STD_INPUT_HANDLE belongs to the host. Disposing our wrapper must not close it.
    $handle = [Microsoft.Win32.SafeHandles.SafeFileHandle]::new(
        [ClipWinInput]::GetStdHandle(-10), $false)
    if ($handle.IsInvalid) { throw 'CW_STREAM' }
    return [IO.FileStream]::new($handle, [IO.FileAccess]::Read, 65536, $false)
}
