set -euo pipefail
M=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
R=/root/stage2/device-tb375fc-17
for f in package/Mt6897Ufs/RootCommands.h package/Mt6897Ufs/Mt6897Ufs.cpp package/Mt6897Ufs/Mt6897UfsBlock.cpp package/Mt6897Ufs/PORTING.md tests/mt6897_ufs_static_test.py; do
  tr -d '\r' < $M/$f > $R/$f
done
cd $R && git status --short
