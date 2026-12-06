# Pass every MediaTek USB device (BROM 0e8d:0003, preloader 0e8d:2000, DA 0e8d:2001, fastboot 0e8d:201c) to WSL
# the moment it appears, so mtkclient / fastboot in WSL see it before the preloader's short window closes.
# Needs the AutoBind policies (usbipd policy add -e Allow -o AutoBind -i 0e8d:XXXX, once, as administrator).
param([int]$Seconds = 1200)
$u = 'C:\Program Files\usbipd-win\usbipd.exe'
# usbipd attaches only to a running WSL 2 distribution
$keep = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object { $_.CommandLine -match 'hakios-keepalive' }
if (-not $keep) { Start-Process -WindowStyle Hidden wsl.exe -ArgumentList '-d', 'Ubuntu-24.04', '--', 'bash', '-c', 'exec -a hakios-keepalive sleep infinity'; Start-Sleep 3 }
$end = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $end) {
    foreach ($line in (cmd.exe /c "`"$u`" list 2>nul")) {
        if ($line -match '^(\S+)\s+0e8d:(\w{4})\s' -and $line -notmatch 'Attached') {
            $busid = $Matches[1]; $id = $Matches[2]
            cmd.exe /c "`"$u`" attach --wsl --busid $busid >nul 2>nul"
            "{0} attach {1} 0e8d:{2}" -f (Get-Date -Format 'HH:mm:ss.fff'), $busid, $id
        }
    }
    Start-Sleep -Milliseconds 250
}
