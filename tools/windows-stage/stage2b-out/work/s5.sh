W=/root/stage1d/work-alpha
M=$W/Mu-Silicium
grep -rn -i "RamDisk\|DarwinBoot\|UniXNU" $M/Platforms/Lenovo/tb375fcPkg/*.fdf $M/Platforms/Lenovo/tb375fcPkg/*.dsc* | head -30
ls $W/tree/package/UniXNUPkg $W/tree/package/UniXNUPkg/*
