# HakiOS MT6897 (Lenovo TB375FC) — device steps from Windows. Dot-source it:
#   . C:\Users\<user>\Desktop\HakiOS\scripts\device\hakios-device.ps1
#
# adb runs on Windows (platform-tools). fastboot runs in WSL: Windows has no driver for MediaTek's
# fastboot (0e8d:201c), so the device is passed through with usbipd (bound once, as administrator:
# usbipd bind --hardware-id 0e8d:201c).
#
# Writes only boot_a (and, for root, init_boot_a). Never lk, dtbo, vbmeta, preloader, seccfg, slot b,
# and never changes the active slot (slot b's lk/dtbo/spmfw are empty: docs/DEVICE_BACKUP.md).
# (not 'Stop': adb, fastboot and usbipd print notes on stderr, which PowerShell 5 would turn into errors.
#  UsbDk, which mtkclient needs on Windows, makes usbipd warn and requires its bind to be --force.)
$ErrorActionPreference = 'Continue'
$script:Adb = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools\adb.exe"
$script:Usbipd = 'C:\Program Files\usbipd-win\usbipd.exe'
$script:Distro = 'Ubuntu-24.04'
$script:WslImages = '/home/<user>/hakios/device-images'          # built boot images, in WSL
$script:WslBackup = '/home/<user>/hakios/device-backup/full'     # the mtkclient readback (stock images)
$script:Logs = 'C:\Users\<user>\Desktop\HakiOS\logs'

function Invoke-Wsl([string]$Command, [switch]$Root) {
    $env:WSL_UTF8 = '1'
    if ($Root) { & wsl.exe -d $script:Distro -u root -- bash -lc $Command } else { & wsl.exe -d $script:Distro -- bash -lc $Command }
}

function Wait-Android([int]$Seconds = 240) {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        $state = & $script:Adb get-state 2>$null
        if ($state -eq 'device' -and ((& $script:Adb shell getprop sys.boot_completed 2>$null) -match '1')) { return $true }
        Start-Sleep 3
    }
    return $false
}

function Start-WslKeepAlive {
    # usbipd attaches only to a running WSL 2 distribution, which stops when idle: keep one process in it
    $running = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object { $_.CommandLine -match 'hakios-keepalive' }
    if (-not $running) {
        Start-Process -WindowStyle Hidden -FilePath wsl.exe -ArgumentList '-d', $script:Distro, '--', 'bash', '-c', 'exec -a hakios-keepalive sleep infinity'
        Start-Sleep 3
    }
}

function Connect-Fastboot([int]$Seconds = 120) {
    # the fastboot device appears on USB, then is attached to WSL (it re-enumerates on every mode change)
    Start-WslKeepAlive
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        $line = cmd.exe /c "`"$script:Usbipd`" list 2>nul" | Select-String '0e8d:201c'
        if ($line) {
            $busid = ($line.Line -split '\s+')[0]
            if ($line.Line -notmatch 'Attached') {
                cmd.exe /c "`"$script:Usbipd`" attach --wsl --busid $busid >nul 2>nul" | Out-Null
            }
            $fb = Invoke-Wsl 'timeout 5 fastboot devices 2>/dev/null' -Root
            if ($fb -match 'fastboot') { return $true }
        }
        Start-Sleep 3
    }
    return $false
}

function Enter-Fastboot {
    if ((& $script:Adb get-state 2>$null) -eq 'device') { & $script:Adb reboot bootloader | Out-Null }
    if (-not (Connect-Fastboot)) { throw 'fastboot device did not appear (hold Volume Down + Power to enter fastboot by hand)' }
    $slot = Invoke-Wsl 'fastboot getvar current-slot 2>&1 | head -1' -Root
    if ($slot -notmatch 'current-slot: a') { throw "refusing: $slot (only slot a is used)" }
}

function Write-Boot([string]$WslImage) {
    # flash boot_a with an image in WSL, then boot it. Checks the slot first; never touches anything else.
    Enter-Fastboot
    $r = Invoke-Wsl "test -f '$WslImage' && sha256sum '$WslImage' && fastboot flash boot_a '$WslImage' 2>&1 && fastboot reboot 2>&1" -Root
    $r | ForEach-Object { "  $_" }
    if (($r -join "`n") -notmatch "Writing 'boot_a'\s+OKAY") { throw 'flashing boot_a failed' }
}

function Restore-Boot {
    # the stock boot_a from the readback (SHA256SUMS-checked)
    Write-Boot "$script:WslBackup/boot_a.bin"
}

function Request-Xnu {
    # one XNU boot: the loader takes "HAKIOS:BOOT-XNU" from ramoops' pmsg zone (loader/mtkloader.c pmsg_take)
    & $script:Adb shell '/debug_ramdisk/su -c "echo HAKIOS:BOOT-XNU > /dev/pmsg0 && sync"'
    & $script:Adb shell '/debug_ramdisk/su -c "reboot"'
}

function Save-Pstore([string]$Name = (Get-Date -Format 'yyyyMMdd-HHmmss')) {
    # what the last boot left in ramoops: the loader's / fbdiag's / XNU's log (console) and pmsg
    if (-not (Wait-Android)) { throw 'Android did not come up' }
    $dir = Join-Path $script:Logs $Name
    New-Item -ItemType Directory -Force $dir | Out-Null
    $files = & $script:Adb shell '/debug_ramdisk/su -c "ls /sys/fs/pstore/"' 2>$null
    foreach ($f in $files) {
        $f = $f.Trim(); if (-not $f) { continue }
        & cmd.exe /c "`"$script:Adb`" exec-out /debug_ramdisk/su -c 'cat /sys/fs/pstore/$f' > `"$dir\$f`""
    }
    Get-ChildItem $dir | Select-Object Name, Length
    return $dir
}
