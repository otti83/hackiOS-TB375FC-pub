W=/root/stage1d/work-alpha
M=$W/Mu-Silicium
grep -n -i "RamDisk\|DarwinBoot\|UniXNU\|Fat\|Partition\|DiskIo" $M/Platforms/Lenovo/tb375fcPkg/tb375fc.fdf $M/Platforms/Lenovo/tb375fcPkg/*.fdf.inc 2>/dev/null | head -30
find $M/Platforms/Lenovo/tb375fcPkg -name "*.fdf*"
R=$W/tree/package/UniXNUPkg/Driver/UniXNURamDiskDxe
ls $R; wc -l $R/*
cat $R/*.c
