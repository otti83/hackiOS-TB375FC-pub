cd /root/stage0/work/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV
grep -i 'unixnu\|darwin' Guid.xref | head
ls Ffs | grep -i 'apriori\|UniXNU'
python3 - <<'EOF'
d = open('FVMAIN.Fv', 'rb').read()
for n in ['UniXNUDxe', 'UniXNURamDiskDxe', 'UniXNU', 'DarwinBoot', 'SimpleFbDxe', 'AdvancedLogDxe', 'DtPlatformDxe', 'UsbBusDxe', 'MsBootPolicy']:
    print(n, n.encode('utf-16le') + b'\0\0' in d)
EOF
grep -n 'WatchDog\|Watchdog' /root/stage0/work/Mu-Silicium/Silicon/Silicium/SiliciumPkg/Sec/*.c 2>/dev/null | head
grep -rn 'PlatformInitialize' /root/stage0/work/Mu-Silicium/Silicon/Silicium/SiliciumPkg/Sec/ | head -3
