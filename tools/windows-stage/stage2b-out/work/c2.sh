S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
F=Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
cd $S && python3 -c "
import importlib.util,sys
s=importlib.util.spec_from_file_location('c','54-compare-fd.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
m.classify('/root/stage1d/work-alpha/$F', b'/root/stage1d/work-alpha', '/root/stage2b/work-repro/$F', b'/root/stage2b/work-repro')
"
file /root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/Sec/Sec.inf /root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/Sec/Sec.c /root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/SiliciumPkg.dec /root/stage1d/work-alpha/Mu-Silicium/Silicon/Silicium/SiliciumPkg/Sec/AArch64/ModuleEntryPoint.S
