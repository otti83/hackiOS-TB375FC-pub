W=/root/stage1d/work-alpha
M=$W/Mu-Silicium
grep -rln "ModuleEntryPoint reached" $M --include=*.c --include=*.S --include=*.h | grep -v Build
P=$M/Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib
ls $P; cat $P/*.S 2>/dev/null; cat $P/AArch64/*.S 2>/dev/null
grep -n "x19\|x2[0-9]" $M/Silicon/Silicium/SiliciumPkg/Sec/AArch64/Helper.S
grep -rn "ArmEnableVFP" $M/Mu_Basecore/ArmPkg/Library/ArmLib/AArch64/*.S | head -3
grep -n -A12 "ASM_FUNC(ArmEnableVFP)\|ASM_FUNC (ArmEnableVFP)" $M/Mu_Basecore/ArmPkg/Library/ArmLib/AArch64/*.S | head -30
xxd -l 64 /mnt/c/Users/<user>/Desktop/HakiOS/stage1d-out/SILICIUM_UEFI-1d-alpha.fd
