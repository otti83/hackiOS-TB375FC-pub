set -e
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
mkdir -p $D/package/Mt6897Ufs
cp $W/package/Mt6897Ufs/* $D/package/Mt6897Ufs/
cp $W/scripts/build-mt6897-ufs.py $D/scripts/
sed -i 's/\r$//' $D/package/Mt6897Ufs/* $D/scripts/build-mt6897-ufs.py
cp $D/scripts/build-mt6897-ufs.py $O/tree/scripts/
ls -la $O/tree/kits/tb375fc | head -3; ls $O/tree/kits/tb375fc/Mt6897Ufs
which llvm-objcopy llvm-ar xcrun || true
export CCC_OVERRIDE_OPTIONS='# +-Wno-missing-designated-field-initializers +-Wno-unused-but-set-global'; cd $O/tree && python3 scripts/build-mt6897-ufs.py
