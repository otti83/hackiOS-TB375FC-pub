U=/root/stage2b/work-qemu-alpha/tree
sed -n 40,110p $U/package/UniXNUPkg/Library/UniXNULib/Boot.c
ls $U/drivers/DarwinBoot $U/drivers/DarwinBoot/*/ | head -30
grep -rn "EFI_UNSUPPORTED" $U/drivers/DarwinBoot --include=*.c | head -30
