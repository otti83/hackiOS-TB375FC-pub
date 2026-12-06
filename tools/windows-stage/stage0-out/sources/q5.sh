cd /root/stage0/work/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV
grep -ho 'EFI_FILE_NAME *= *[^ ]*' FVMAIN_COMPACT.inf FVMAIN.inf | awk -F/ '{print $(NF-1)}' | sed 's/^[0-9A-Fa-f-]\{36\}//' > /root/stage0/out/fv-modules.txt
tr '\n' ' ' < /root/stage0/out/fv-modules.txt; echo
rm -f /root/stage0/out/fvmain-modules.txt
