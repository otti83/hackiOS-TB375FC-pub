B=/root/stage2b/work-alpha/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB
D=$B/AARCH64/SiliciumPkg/Sec/Sec/DEBUG
head -12 $D/Sec.dll.map; grep -n -E "ModuleEntryPoint|PlatformAssemblyInitialize|ArmEnableVFP|SetupExceptionLevel1|SecEntry|SecMain|BuildGuidDataHob" $D/Sec.dll.map | head -20
grep -n -i -A3 "Sec " $B/FV/FVMAIN_COMPACT.Fv.map | head -12
llvm-readobj --file-headers $D/Sec.efi 2>&1 | grep -i -E "ImageBase|AddressOfEntryPoint|Machine" 
