D=/root/stage2b/work-alpha/tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c
grep -n -i "lzfse\|lzss\|lzvn\|compress\|im4p\|bvx\|comp" $D | head -20
grep -c . $D
ls /root/stage2b/work-alpha/Mu-Silicium/Mu_Basecore/MdeModulePkg/Library/LzmaCustomDecompressLib/Sdk/C/ 2>/dev/null
wc -l /root/stage2b/work-alpha/Mu-Silicium/Mu_Basecore/MdeModulePkg/Library/LzmaCustomDecompressLib/Sdk/C/LzmaDec.[ch] 2>/dev/null
head -30 /root/stage2b/work-alpha/Mu-Silicium/Mu_Basecore/MdeModulePkg/Library/LzmaCustomDecompressLib/Sdk/C/LzmaDec.c
