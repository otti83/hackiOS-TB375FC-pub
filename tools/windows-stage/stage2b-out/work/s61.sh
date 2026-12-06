S=/root/stage2b/work-alpha/Mu-Silicium/Mu_Basecore/MdeModulePkg/Library/LzmaCustomDecompressLib/Sdk/C
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/v3/lzma-src
mkdir -p $D; cp $S/LzmaDec.c $S/LzmaDec.h $S/7zTypes.h $S/Precomp.h $S/Compiler.h $D/
cat $S/Precomp.h; echo ====; cat $S/Compiler.h; echo ====; grep -n "include\|memcpy\|memset" $S/LzmaDec.c $S/7zTypes.h | head -20
ls $S/../../; head -20 $S/../../LzmaDecompress.c 2>/dev/null
