set -e
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
cp $W/package/Mt6897Ufs/* $D/package/Mt6897Ufs/
cp $W/tests/mt6897_ufs_static_test.py $W/tests/mt6897_ufs_chunk_test.py $W/tests/mt6897_ufs_window_test.py $W/tests/s3_verify.py $D/tests/
cp $W/scripts/build-mt6897-ufs.py $W/scripts/v16-menu.sh $D/scripts/
sed -i 's/\r$//' $D/package/Mt6897Ufs/* $D/tests/mt6897_ufs_static_test.py $D/tests/mt6897_ufs_chunk_test.py $D/tests/mt6897_ufs_window_test.py \
	$D/tests/s3_verify.py $D/scripts/build-mt6897-ufs.py $D/scripts/v16-menu.sh
cd $D
export GIT_AUTHOR_NAME=HakiOS GIT_AUTHOR_EMAIL=hakios@localhost GIT_COMMITTER_NAME=HakiOS GIT_COMMITTER_EMAIL=hakios@localhost
git add -A
git commit -q -F - <<'MSG'
v16 (S3): Mt6897Ufs write window = last 256 MiB of super (hakios-ufs=5)

- Reuses ShengUfs's persistent-store window unchanged (hostStoreOpen, hostInWindow, hostWrite4k,
  hostSyncCache); local patch 1 makes its LUN configurable (ROOT_STORE_LUN, ShengUfs default 0; ours 2).
- Window LU2 2738176..2803711, opened only after guards: the GPT still has super at 444416..2803711, and
  the test blocks are zero or carry this test's own header.
- One block-device class, two instances: whole LU2 read-only (as v15b), the window writable;
  doSynchronize -> SYNCHRONIZE CACHE(10).
- Diagnostics: run ID from the pmsg ring, 4 MiB + last-block pattern write, SYNCHRONIZE CACHE, read-back
  compare, negative tests (one past the end via IOMedia and the device, LBA 2738175 and an end-crossing
  range at the transport, super IOMedia write), transport command counter unchanged.
- Tests: static test (RootCommands.h = ShengUfs + patch 1 only), mt6897_ufs_window_test.py (real
  allow-list code compiled on the host; pattern == s3_verify.py), s3_verify.py for the Android-side check.

MSG
git log --oneline -1
