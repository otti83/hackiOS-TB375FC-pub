# v18d host tests (UniXNU-Build). KERNEL=path to a built kernel.macho (optional).
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
H=/mnt/c/Users/<user>/Desktop/HakiOS
D=${D:-/root/stage2/device-tb375fc-17}
R=$(dirname "$(find $H/third_party/ufs-compare/ShengUfs -name RootQueue.h | head -1)")
echo "== ShengUfs ref $R"
python3 $D/tests/mt6897_ufs_static_test.py $D/package/Mt6897Ufs "$R" $O/tree/build/mt6897-ufs ${KERNEL:-} > /tmp/st19.txt 2>&1; echo "static rc=$?"
grep -v '^PASS' /tmp/st19.txt; echo "PASS lines: $(grep -c ^PASS /tmp/st19.txt)"
python3 $D/tests/mt6897_ufs_window_test.py $D/package/Mt6897Ufs > /tmp/wt19.txt 2>&1; echo "window rc=$?"; grep -v '^PASS' /tmp/wt19.txt; echo "PASS lines: $(grep -c ^PASS /tmp/wt19.txt)"
python3 $D/tests/mt6897_ufs_chunk_test.py $D/package/Mt6897Ufs | tail -1
python3 $D/tests/mt6897_ufs_root_test.py "$R" /root/stage2/hakios-manifest.bin | tail -3
# v18 additions: the reused SourceRootBinding.cpp is byte-identical to billyham07 cc4da0e, and no new write opcode appeared.
echo "== SourceRootBinding.cpp vs billyham07 cc4da0e (git blob, LF): $(git -C $H/third_party/ufs-compare/UniXNU-tb375fc show cc4da0e:package/SourceRootBinding.cpp | cmp -s - $D/package/Mt6897Ufs/SourceRootBinding.cpp && echo identical || echo DIFFERS)"
DB=/root/stage2b/work-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi
(cd $D/tests && python3 wdt_exit_test.py $H/stage2-out/kernel-v19/mach.development.bcm2837.unstripped.noctf $H/stage2-out/payload-v19/payload-kernel.macho $O/logs/payload-patch.log $DB 2>&1 | tail -3)
# v18b: late registration of every name-allocated IOBlockStorageDevice subclass (NativeRamBlock was missing in v18).
python3 $D/tests/mt6897_late_classes_test.py $O/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf $O/tree/build | tail -14
# v18d: ring flood protection in the kernel patch; fail-stop only with the boot-arg; status line every 10 s.
P=$D/patches/xnu/hakios-ramoops-console.patch; K=$D/package/Mt6897Ufs
c() { if eval "$1"; then echo "PASS $2"; else echo "FAIL $2"; fi; }
c "grep -q 'hk_lbn == hk_prevn && hk_lb_same()' $P" "ring: identical repeats only counted"
c "grep -q '(last line repeated ' $P" "ring: repeat count written"
c "grep -q 'hakios_prz_flush();               /\* v18d' $P" "ring: flushed before the PSCI reset"
c "grep -q 'if ((hk_pulses % 10) == 0) {      /\* v18d' $P" "ring: repeat count at least every 10 s"
c "grep -q 'hk_keep_armed && at == hk_keep_lo' $P" "ring: early-boot keep region skipped on wrap"
c "grep -q 'PE_parse_boot_argn (\"hakios-ufs-fail-stop\", &on, sizeof (on)) || on != 1) return;' $K/Mt6897Ufs.cpp" "fail-stop only with hakios-ufs-fail-stop=1"
c "[ \$(grep -c 'checked (host' $K/Mt6897Ufs.cpp) -eq 6 ]" "all 6 transport entry points report failures"
c "grep -q 'clock_interval_to_deadline (10, NSEC_PER_SEC, &deadline);' $K/Mt6897UfsBlock.cpp && grep -q 'K-ufs9: status t=%us' $K/Mt6897UfsBlock.cpp" "status line every 10 s (with t=, never collapsed)"
# v19: the display archive, the crash hooks, the screen hand-off, the launch policy, the reused sources.
NL=$O/tree/build/native-legacy-display
U=/mnt/c/Users/<user>/Desktop/HakiOS/third_party/ui-compare
c "[ -f $NL/libNativeLegacyDisplay.late.a ] && python3 -c \"import json,hashlib,sys;r=json.load(open('$NL/build-report.json'));sys.exit(hashlib.sha256(open('$NL/libNativeLegacyDisplay.late.a','rb').read()).hexdigest()!=r['archive_sha256'])\"" "display: late archive matches its build-report"
c "cmp -s <(tr -d '\r' < $U/UniXNU-sirius/package/KeyStoreProbe.cpp) $D/package/KeyStoreProbe.cpp" "KeyStoreProbe.cpp == UniXNU-sirius ac0c900"
c "cmp -s <(tr -d '\r' < $U/UniXNU-sirius/package/BootWatchdogPolicy.c) $D/package/BootWatchdogPolicy.c" "BootWatchdogPolicy.c == UniXNU-sirius ac0c900"
c "cmp -s <(tr -d '\r' < $U/UniXNU-sirius/scripts/data/mobile-graphics-legacy-abi.json) <(tr -d '\r' < $D/scripts/data/mobile-graphics-legacy-abi.json)" "21H461 ABI json == UniXNU-sirius ac0c900"
c "! grep -q 'sirius_' $D/package/LegacyDisplayProbe.cpp" "display probe: no sirius hardware calls"
c "[ \$(diff <(tr -d '\r' < $U/UniXNU-sirius/package/LegacyDisplayProbe.cpp) $D/package/LegacyDisplayProbe.cpp | grep -c '^[<>]') -lt 40 ]" "display probe: small diff from sirius"
K=$O/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf
for s in _native_legacy_display_probe _native_legacy_display_late_probe _native_keystore_probe _hakios_screen_yield _hakios_bp_user_fault2 _hakios_bp_exit2 _sheng_boot_watchdog_policy _boot_progress_prepare_scanout; do
  c "llvm-nm $K 2>/dev/null | grep -q ' [TtSsWw] $s\$'" "kernel defines $s"
done
c "[ \$(llvm-nm $K | grep -c ' _sheng_boot_watchdog_policy\$') -eq 1 ] && python3 -c \"import subprocess,sys;s={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm','$K'],text=True).splitlines() if len(l.split())==3};sys.exit(abs(s['_sheng_boot_watchdog_policy']-s['_native_keystore_probe'])>0x100000)\"" "one launch policy definition, the archive's (sirius), not the weak default"
P=$D/patches/xnu/hakios-ramoops-console.patch
c "grep -q 'task_shared_region_slide' $P && grep -q 'hakios_bp_exit2((pid)' $P" "crash hooks pass the slide and the exit reason"
c "grep -q 'int hk_policy = sheng_boot_watchdog_policy(p, (uint64_t)scratch_addr);' $P" "kern_exec: launch policy after the Data mount, logged"
