W=/root/stage1d/work-alpha
M=$W/Mu-Silicium
grep -rn -i "DAEE82E6\|EntryArg\|gSiliciumPkgEntryArg" $M --include=*.c --include=*.h --include=*.dec --include=*.S --include=*.inf --include=*.py 2>/dev/null | grep -v /Build/ | head -20
echo == unixnu
grep -rn -i "DAEE82E6\|EntryArg" /root/stage2/UniXNU --include=*.c --include=*.h --include=*.dec --include=*.py --include=*.md --include=*.patch --include=*.S 2>/dev/null | head -20
echo == sec
ls $M/Silicon/Silicium/SiliciumPkg/Sec/
grep -n "x0\|ModuleEntry\|Argument\|SecMain\|BuildGuid" $M/Silicon/Silicium/SiliciumPkg/Sec/*.c $M/Silicon/Silicium/SiliciumPkg/Sec/AArch64/*.S 2>/dev/null | head -40
cd $M && git log --oneline -1 2>/dev/null
