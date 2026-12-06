set -euo pipefail
# v22b builds from a clean worktree (v22 commit f52a134 + the five v22b files), because the main checkout carries another session's
# uncommitted touch work (LegacyDisplayProbe.cpp, build-tb375fc-legacy-display.py, Tb375fcTouchDiag.cpp, v23t-menu.sh).
R=/root/stage2/device-tb375fc-17
W=/root/stage2/device-v22b
cd $R
[ -d $W ] || git worktree add -q --detach $W f52a134
for f in package/Mt6897Ufs/RootCommands.h package/Mt6897Ufs/Mt6897Ufs.cpp package/Mt6897Ufs/Mt6897UfsBlock.cpp package/Mt6897Ufs/PORTING.md tests/mt6897_ufs_static_test.py; do
  cp $R/$f $W/$f
done
cd $W && git status --short
