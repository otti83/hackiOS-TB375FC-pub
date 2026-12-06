U=/root/stage2b/work-qemu-alpha/tree/package/UniXNUPkg/Library/UniXNULib
grep -n "staged kext\|EFI_UNSUPPORTED\|LocateProtocol\|gDarwinBoot\|Darwin" $U/*.c | head -40
