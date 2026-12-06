W=/root/stage1d/work-alpha
M=$W/Mu-Silicium
S=$M/Silicon/Silicium/SiliciumPkg/Sec
cat $S/AArch64/ModuleEntryPoint.S
echo =========== SEC.C
cat $S/Sec.c
echo ====== inf
cat $S/Sec.inf
grep -n "Guid" $M/Silicon/Silicium/SiliciumPkg/SiliciumPkg.dec | head -30
sed -n 85,110p /root/stage2/UniXNU/docs/devices/marble-milacy.md
