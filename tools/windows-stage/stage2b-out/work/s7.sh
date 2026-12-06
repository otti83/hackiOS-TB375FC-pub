W=/root/stage1d/work-alpha
M=$W/Mu-Silicium
grep -n "INF\|!include" $M/Platforms/Lenovo/tb375fcPkg/tb375fc.fdf | head -80
grep -rn "!include" $M/Platforms/Lenovo/tb375fcPkg/*.fdf* | head
echo ==== MM
grep -n "0x4\|0x6\|0x5" $M/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c | head -50
echo ==== config load
grep -n -i "toml\|SimpleFileSystem\|OpenVolume\|Payloads" $W/tree/package/UniXNUPkg/Library/UniXNULib/*.c | head -40
