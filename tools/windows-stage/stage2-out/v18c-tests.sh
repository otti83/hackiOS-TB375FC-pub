# v18c host tests (UniXNU-Build). KERNEL=path to a built kernel.macho (optional).
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
H=/mnt/c/Users/<user>/Desktop/HakiOS
D=${D:-/root/stage2/device-tb375fc-17}
R=$(dirname "$(find $H/third_party/ufs-compare/ShengUfs -name RootQueue.h | head -1)")
echo "== ShengUfs ref $R"
python3 $D/tests/mt6897_ufs_static_test.py $D/package/Mt6897Ufs "$R" $O/tree/build/mt6897-ufs ${KERNEL:-} > /tmp/st18.txt 2>&1; echo "static rc=$?"
grep -v '^PASS' /tmp/st18.txt; echo "PASS lines: $(grep -c ^PASS /tmp/st18.txt)"
python3 $D/tests/mt6897_ufs_window_test.py $D/package/Mt6897Ufs > /tmp/wt18.txt 2>&1; echo "window rc=$?"; grep -v '^PASS' /tmp/wt18.txt; echo "PASS lines: $(grep -c ^PASS /tmp/wt18.txt)"
python3 $D/tests/mt6897_ufs_chunk_test.py $D/package/Mt6897Ufs | tail -1
python3 $D/tests/mt6897_ufs_root_test.py "$R" /root/stage2/hakios-manifest.bin | tail -3
# v18 additions: the reused SourceRootBinding.cpp is byte-identical to billyham07 cc4da0e, and no new write opcode appeared.
echo "== SourceRootBinding.cpp vs billyham07 cc4da0e (git blob, LF): $(git -C $H/third_party/ufs-compare/UniXNU-tb375fc show cc4da0e:package/SourceRootBinding.cpp | cmp -s - $D/package/Mt6897Ufs/SourceRootBinding.cpp && echo identical || echo DIFFERS)"
DB=/root/stage2b/work-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi
(cd $D/tests && python3 wdt_exit_test.py $H/stage2-out/kernel-v18c/mach.development.bcm2837.unstripped.noctf $H/stage2-out/payload-v18c/payload-kernel.macho $O/logs/payload-patch.log $DB 2>&1 | tail -3)
# v18b: late registration of every name-allocated IOBlockStorageDevice subclass (NativeRamBlock was missing in v18).
python3 $D/tests/mt6897_late_classes_test.py $O/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf $O/tree/build | tail -14
