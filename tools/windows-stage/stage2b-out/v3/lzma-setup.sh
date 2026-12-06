set -e
R=~/hakios/xnu-kernel-mtk-helio/loader/lzma
V=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/v3
mkdir -p $R
cp $V/lzma-src/LzmaDec.c $V/lzma-src/LzmaDec.h $V/lzma-src/7zTypes.h $V/lzma-src/Precomp.h $V/lzma-src/Compiler.h $R/
sed -i 's/\r$//' $R/*
python3 - <<'PY'
p='/home/<user>/hakios/xnu-kernel-mtk-helio/loader/lzma/LzmaDec.c'
t=open(p).read()
o='#ifndef EFIAPI\n  #include <string.h>\n#endif\n'
assert t.count(o)==1
t=t.replace(o,'/* HakiOS mtkloader: no libc headers in a freestanding build; the loader has its own memcpy */\nvoid *memcpy(void *dst, const void *src, size_t n);\n')
open(p,'w').write(t)
PY
grep -n "NUM_BASE_PROBS\|define LzmaProps_GetNumProbs\|LZMA_LIT_SIZE " $R/LzmaDec.c | head
cat > $R/README <<'TXT'
LzmaDec.c, LzmaDec.h, 7zTypes.h, Precomp.h, Compiler.h: Igor Pavlov's LZMA SDK decoder (public domain),
taken unchanged from EDK2 (Mu_Basecore MdeModulePkg/Library/LzmaCustomDecompressLib/Sdk/C, the copy the UEFI
firmware itself decompresses FVMAIN with) except one line in LzmaDec.c: <string.h> is replaced by a memcpy
declaration (the loader is freestanding and has its own memcpy). mtkloader.c includes LzmaDec.c for the UEFI
payload only (uefipl.h UEPL_FLAG_LZMA).
TXT
python3 -c "
import lzma; d=open('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img','rb').read()
open('/tmp/pl.lzma','wb').write(lzma.compress(d, format=lzma.FORMAT_ALONE, preset=9|lzma.PRESET_EXTREME))"
cd ~/hakios/xnu-kernel-mtk-helio/loader
cc -O2 -I. $V/lzma-host.c -o /tmp/lzma-host
/tmp/lzma-host /tmp/pl.lzma 67108864 /tmp/pl.out
cmp /tmp/pl.out /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img && echo "decoded == payload.img"
/tmp/lzma-host /tmp/pl.lzma 67108863 || true
ls -l /tmp/pl.lzma; rm -f /tmp/pl.out
