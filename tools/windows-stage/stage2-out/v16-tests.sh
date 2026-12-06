# v16 host tests (UniXNU-Build). KERNEL=path to a built kernel.macho (optional).
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
H=/mnt/c/Users/<user>/Desktop/HakiOS
D=${D:-/root/stage2/device-tb375fc-17}
R=$(dirname "$(find $H/third_party/ufs-compare/ShengUfs -name RootQueue.h | head -1)")
echo "== ShengUfs ref $R"
python3 $D/tests/mt6897_ufs_static_test.py $D/package/Mt6897Ufs "$R" $O/tree/build/mt6897-ufs ${KERNEL:-} > /tmp/st16.txt 2>&1; echo "static rc=$?"
grep -v '^PASS' /tmp/st16.txt; echo "PASS lines: $(grep -c ^PASS /tmp/st16.txt)"
python3 $D/tests/mt6897_ufs_window_test.py $D/package/Mt6897Ufs > /tmp/wt16.txt 2>&1; echo "window rc=$?"; grep -v '^PASS' /tmp/wt16.txt; echo "PASS lines: $(grep -c ^PASS /tmp/wt16.txt)"
python3 $D/tests/mt6897_ufs_chunk_test.py $D/package/Mt6897Ufs | tail -1
