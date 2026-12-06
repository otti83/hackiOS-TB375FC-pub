S=/root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/Sec
cat $S/Sec.h | grep -v "^$"; grep -n "SecEntry\|x19" $S/AArch64/*.S $S/AArch64/ArchSec.c
grep -rn "BuildGuidDataHob" /root/stage1d/work-alpha/Mu-Silicium/Mu_Basecore/EmbeddedPkg/Library/PrePiHobLib/Hob.c | head -3
grep -n "HobLib\|PrePiHobLib" /root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/SiliciumPkg.dsc.inc | head
grep -n "^\[Guids\]" -A3 /root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/SiliciumPkg.dec
ls /root/stage1d/work-alpha/Mu-Silicium/Build 2>&1 | head -2
