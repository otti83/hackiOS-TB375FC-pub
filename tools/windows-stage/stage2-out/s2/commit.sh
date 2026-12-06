set -e
export GIT_AUTHOR_NAME=HakiOS GIT_AUTHOR_EMAIL=hakios@localhost GIT_COMMITTER_NAME=HakiOS GIT_COMMITTER_EMAIL=hakios@localhost
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
mkdir -p $D/package/Mt6897Ufs $D/tests
cp $W/package/Mt6897Ufs/* $D/package/Mt6897Ufs/
cp $W/scripts/build-mt6897-ufs.py $W/scripts/v15-menu.sh $D/scripts/
cp $W/board.toml $D/board.toml; cp $W/configs/tb375fc_defconfig $D/configs/tb375fc_defconfig
cp $W/tests/mt6897_ufs_static_test.py $D/tests/
sed -i 's/\r$//' $D/package/Mt6897Ufs/*.cpp $D/package/Mt6897Ufs/*.h $D/package/Mt6897Ufs/*.md $D/scripts/build-mt6897-ufs.py $D/scripts/v15-menu.sh $D/board.toml $D/configs/tb375fc_defconfig $D/tests/mt6897_ufs_static_test.py
cd $D; git add -A; git commit -q -m "v15 (S2): Mt6897Ufs, the ShengUfs UFS transport ported to MT6897, read-only

package/Mt6897Ufs: ShengUfs 02a67a7 generic headers unchanged; port glue from NativeUfs.cpp (SM8550 SMMU/GCC removed,
INTID 200); MT6897 cold init (v14 + vendor MTCMOS, host reset, REFCLK notify, VSx LPM) and billyham07 cc4da0e HS switch;
whole-LU2 IOBlockStorageDevice with billyham07's late registration. scripts/build-mt6897-ufs.py fills the
CONFIG_XNU_NATIVE_UFS archive slot (late init done on the assembly). Gated by hakios-ufs=4. v15-menu.sh, static test.
Host: static 32/32, verify_candidate ALL PASSED, QEMU s0/s4 PSCI reset. Not run on the device.

cd /root/stage2/xnu-hakios; git switch -q hakios/v14s-ufs-s1; git switch -q -c hakios/v15-ufs-s2
git commit -q --allow-empty -m "v15 (S2): kernel source unchanged from v14s

The UFS driver is an external archive (device-tb375fc-17 package/Mt6897Ufs, build-mt6897-ufs.py) linked through
CONFIG_XNU_NATIVE_UFS; no XNU source change. Kernel 75953658... (framework build 115-kernel-v15).

