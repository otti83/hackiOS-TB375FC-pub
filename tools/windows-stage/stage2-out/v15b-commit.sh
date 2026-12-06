set -e
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
cp $W/package/Mt6897Ufs/* $D/package/Mt6897Ufs/
cp $W/tests/mt6897_ufs_static_test.py $W/tests/mt6897_ufs_chunk_test.py $D/tests/
cp $W/scripts/v15b-menu.sh $D/scripts/
sed -i 's/\r$//' $D/package/Mt6897Ufs/* $D/tests/mt6897_ufs_static_test.py $D/tests/mt6897_ufs_chunk_test.py $D/scripts/v15b-menu.sh
cd $D
export GIT_AUTHOR_NAME=HakiOS GIT_AUTHOR_EMAIL=hakios@localhost GIT_COMMITTER_NAME=HakiOS GIT_COMMITTER_EMAIL=hakios@localhost
git add -A
git commit -q -F - <<'MSG'
v15b: Mt6897Ufs diagnostic and descriptor-order fixes

- The v15 "super first16 = MiB 7" was the diagnostic's own bug (eight 1 MiB reads into one buffer, printed
  afterwards); the driver chunk loop was correct (tests/mt6897_ufs_chunk_test.py emulates it).
  Diagnostics now verify super MiB 0..7 against Android (one 8 MiB read, eight 1 MiB reads, 3 MiB at 5 MiB)
  and log K-ufs4: VERIFY PASS/FAIL.
- mtkDeviceSetup (descriptor via ShengUfs hostQueryReadDesc, Samsung quirk, HS switch) now runs after
  gHost.ready (the descriptor read returned len=0 before); static test checks the order.
- Reused ShengUfs/billyham07 code unchanged (PORTING.md "v15b fixes").

MSG
git log --oneline -1
