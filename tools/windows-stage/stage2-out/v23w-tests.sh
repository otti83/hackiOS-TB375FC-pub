# v23w host tests (v22b tests + the v23t SPI test + the v23w touch/HID tests; D = the main device tree)
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
H=/mnt/c/Users/<user>/Desktop/HakiOS
D=${D:-/root/stage2/device-tb375fc-17}
R=$(dirname "$(find $H/third_party/ufs-compare/ShengUfs -name RootQueue.h | head -1)")
echo "== ShengUfs ref $R"
python3 $D/tests/mt6897_ufs_static_test.py $D/package/Mt6897Ufs "$R" $O/tree/build/mt6897-ufs ${KERNEL:-} > /tmp/st23w.txt 2>&1; echo "static rc=$?"
grep -v '^PASS' /tmp/st23w.txt; echo "PASS lines: $(grep -c ^PASS /tmp/st23w.txt)"
python3 $D/tests/mt6897_ufs_window_test.py $D/package/Mt6897Ufs > /tmp/wt23w.txt 2>&1; echo "window rc=$?"; grep -v '^PASS' /tmp/wt23w.txt; echo "PASS lines: $(grep -c ^PASS /tmp/wt23w.txt)"
python3 $D/tests/mt6897_ufs_chunk_test.py $D/package/Mt6897Ufs | tail -1
python3 $D/tests/mt6897_ufs_root_test.py "$R" /root/stage2/hakios-manifest.bin | tail -3
# v18 additions: the reused SourceRootBinding.cpp is byte-identical to billyham07 cc4da0e, and no new write opcode appeared.
echo "== SourceRootBinding.cpp vs billyham07 cc4da0e (git blob, LF): $(git -C $H/third_party/ufs-compare/UniXNU-tb375fc show cc4da0e:package/SourceRootBinding.cpp | cmp -s - $D/package/Mt6897Ufs/SourceRootBinding.cpp && echo identical || echo DIFFERS)"
DB=/root/stage2b/work-v21db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi
(cd $D/tests && DBMODE=0x2200007d python3 wdt_exit_test.py $H/stage2-out/kernel-v23w/mach.development.bcm2837.unstripped.noctf $H/stage2-out/payload-v23w/payload-kernel.macho $O/logs/payload-patch.log $DB 2>&1 | tail -3)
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
c "! grep 'sirius_' $D/package/LegacyDisplayProbe.cpp | grep -v -q 'sirius_hid_touch_start'" "display probe: no sirius hardware calls (v23w: only the reused HID probe sirius_hid_touch_start)"
c "[ \$(diff <(tr -d '\r' < $U/UniXNU-sirius/package/LegacyDisplayProbe.cpp) $D/package/LegacyDisplayProbe.cpp | grep -c '^[<>]') -lt 40 ]" "display probe: small diff from sirius"
K=$O/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf
for s in _native_legacy_display_probe _native_legacy_display_late_probe _native_keystore_probe _hakios_screen_yield _hakios_bp_user_fault2 _hakios_bp_exit2 _sheng_boot_watchdog_policy _boot_progress_prepare_scanout; do
  c "llvm-nm $K 2>/dev/null | grep -q ' [TtSsWw] $s\$'" "kernel defines $s"
done
c "[ \$(llvm-nm $K | grep -c ' _sheng_boot_watchdog_policy\$') -eq 1 ] && python3 -c \"import subprocess,sys;s={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm','$K'],text=True).splitlines() if len(l.split())==3};sys.exit(abs(s['_sheng_boot_watchdog_policy']-s['_native_keystore_probe'])>0x100000)\"" "one launch policy definition, the archive's (sirius), not the weak default"
P=$D/patches/xnu/hakios-ramoops-console.patch
c "grep -q 'task_shared_region_slide' $P && grep -q 'hakios_bp_exit2((pid)' $P" "crash hooks pass the slide and the exit reason"
c "grep -q 'int hk_policy = sheng_boot_watchdog_policy(p, (uint64_t)scratch_addr);' $P" "kern_exec: launch policy after the Data mount, logged"
# v20: the window, sheng-lite, the mem/exec ring lines, the K-ufs8 line.
c "grep -q '^owned_memory_size = \"0x130000000\"' $D/board.toml" "board: owned_memory_size 0x130000000 (4.75 GiB)"
T=$H/stage2-out/payload-v23w/unixnu.toml
c "grep -q 'sheng-lite=1' $T && [ \$(grep -c 'sheng-lite=1' $T) -eq 5 ]" "menu: sheng-lite=1 on u, t, o, p and i2 only"
c "python3 -c \"import re,sys;a=re.findall(r'args = \\\"([^\\\"]+)\\\"',open('$T').read());sys.exit(max(map(len,a))>=1000)\"" "menu: every args line < 1000 chars"
c "grep -q 'hakios-stop-after=600' $T" "menu: STOP 600"
P=$D/patches/xnu/hakios-ramoops-console.patch
c "grep -q 'hk_cat(ml, sizeof(ml) - 1, \"mem: t=\");' $P && grep -q 'memorystatus_available_pages_critical' $P && grep -q 'c_segment_pages_compressed' $P" "ring: mem line every 10 s"
c "grep -q 'hk_starts(stage, \"exec process signature accepted\")' $P && grep -q 'hk_exec_lines, 1, __ATOMIC_RELAXED) < 1000' $P" "ring: every accepted exec, budget 1000"
c "grep -q 'if (ns == 1) {' $P" "jetsam exits counted"
for s in _vm_page_free_count _memorystatus_available_pages _memorystatus_available_pages_critical _c_segment_pages_compressed; do
  c "llvm-nm $K 2>/dev/null | grep -q ' [SsDdBb] $s\$'" "kernel data symbol $s exists (linked by the mem line)"
done
c "! grep -q 'char dataBsd\[32\] = \"MISSING\"' $D/package/Mt6897Ufs/Mt6897UfsBlock.cpp && grep -q 'raw APFS container on %s' $D/package/Mt6897Ufs/Mt6897UfsBlock.cpp" "K-ufs8: raw-container Data line instead of a false MISSING"
# v21: the FD (boot chain) and the span line.
W21=/root/stage2b/work-v21db
c "python3 $D/tests/memmap_v21_test.py $W21/Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c /root/stage0/inputs/private/live-fdt.dts 0x130000000 0x7c000 > /tmp/mm21.txt 2>&1" "FD map vs the live device tree (memmap_v21_test.py: no free descriptor on a reservation, window placement)"
cat /tmp/mm21.txt
c "python3 $D/tests/memmap_v21_test.py $W21/../work-qemu-v21db/Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c /root/stage0/inputs/private/live-fdt.dts 0x130000000 0x7c000 > /dev/null 2>&1" "QEMU FD map: the same checks"
c "strings $DB | grep -q 'XNU window 0x%lx..0x%lx' && strings $DB | grep -q 'map %2u 0x%09lx..0x%09lx'" "DarwinBoot.efi logs the window and the map"
c "grep -q 'XNU window 0x10007C000..0x23007C000 (0x130000000 bytes)' $H/stage2-out/qemu/v21-s0/ring.txt && grep -q 'mem: span phys=0x10007c000 max_mem=0x130000000' $H/stage2-out/qemu/v21-s0/ring.txt" "QEMU s0: window at 0x10007c000, 4.75 GiB, as the kernel sees it"
c "grep -q 'QEMU RESET (PSCI SYSTEM_RESET)' $H/stage2-out/qemu/v21-s0.log" "QEMU s0: ends in the PSCI reset"
c "grep -q 'hk_cat(sl, sizeof(sl) - 1, \"mem: span phys=\");' $D/patches/xnu/hakios-ramoops-console.patch && ! grep -q '16 KiB pages' $D/patches/xnu/hakios-ramoops-console.patch" "kernel: span line, 4 KiB comments"
c "llvm-objdump -d --no-show-raw-insn $DB | python3 -c 'import re,sys;L=sys.stdin.read().splitlines();m=lambda v:[i for i,l in enumerate(L) if re.search(r\"mov\s+(w\d+), #\"+v+r\"\b\",l) and any(\"movk\" in x and \"#0x2200, lsl #16\" in x for x in L[i:i+4])];sys.exit(not (len(m(\"0x7d\"))>=1 and len(m(\"0x81\"))==0))'" "DarwinBoot.efi: MODE 0x2200007d built, no 0x22000081 left"
# v22: the posters off by label (entries o and i2, not p), the fixed battery in the display archive.
T=$H/stage2-out/payload-v23w/unixnu.toml
L4='sheng-disable-jobs=com.apple.WallpaperKit.CollectionsPoster,com.apple.WatchFacesWallpaperSupport.KaleidoscopePoster,com.apple.NanoUniverse.AegirProxyApp.AegirPoster,com.apple.UnityPoster.UnityPosterExtension'
c "[ \$(grep -c -- '$L4' $T) -eq 4 ]" "menu: the four poster labels on four entries (u, t, o, i2)"
c "grep -q 'default = \"u\"' $T" "menu: default u (v23w)"
NL=$O/tree/build/native-legacy-display
c "llvm-nm $NL/Tb375fcBattery.late.o | grep -q ' T __GLOBAL__sub_I_Tb375fcBattery.cpp\$' && ! llvm-objdump -h $NL/Tb375fcBattery.late.o | grep -q __mod_init_func" "battery: late initializer globalized, no __mod_init_func (make_late)"
for s in _tb375fc_battery_probe _tb375fc_battery_start __ZN14Tb375fcBattery10gMetaClassE; do
  c "llvm-nm $K 2>/dev/null | grep -q ' [TtSsDdBb] $s\$'" "kernel defines $s"
done
c "llvm-objdump -d --no-show-raw-insn --disassemble-symbols=_native_legacy_display_late_probe $K | grep -q 'bl.*_tb375fc_battery_probe'" "late probe calls the battery probe"
c "python3 -c \"import json,sys;r=json.load(open('$NL/build-report.json'));sys.exit('kits/tb375fc/Tb375fcBattery.cpp' not in r['source_sha256'])\"" "build report lists Tb375fcBattery.cpp"
S=/mnt/c/Users/<user>/Desktop/HakiOS/third_party/ui-compare/UniXNU-sheng/package/ShengBattery.cpp
c "for k in setBatteryInstalled setExternalConnected setExternalChargeCapable AppleRawExternalConnected setIsCharging setAtCriticalLevel setCurrentCapacity 'setMaxCapacity(100)' setVoltage setAmperage setTimeRemaining FullyCharged InstantAmperage kIOPMPSAdapterDetailsKey registerService updateStatus; do grep -q \"\$k\" $S && grep -q \"\$k\" $D/package/Tb375fcBattery.cpp || exit 1; done" "battery: every property ShengBattery::publish sets is set (same calls)"
c "python3 -c \"import sys;t=open('$T').read();e={b.split(chr(34))[1]:b for b in t.split('entry')[1:]};sys.exit(not('sheng-disable-jobs' in e['o'] and 'sheng-disable-jobs' in e['u'] and 'sheng-disable-jobs' in e['i2'] and 'sheng-disable-jobs' not in e['p']))\"" "menu: the four poster labels disabled on o and i2, not on p"
# v22b: UFS local patch 2 (the static test above checks RootCommands.h = ShengUfs + patches 1 and 2 exactly).
for s in _mt6897_ufs_max_wait_ms _mt6897_ufs_slow_waits; do
  c "llvm-nm $K 2>/dev/null | grep -q ' [TtSs] $s\$'" "kernel defines $s"
done
c "strings $K | grep -q 'wait max=%llums slow=%llu'" "K-ufs9 status line carries the wait statistics"
c "grep -q 'PASS RootCommands.h = ShengUfs 02a67a7 + local patches 1 (store LUN) and 2' /tmp/st23w.txt && grep -q 'PASS port timeouts = Linux sd' /tmp/st23w.txt" "static test: patch 2 exact, Linux sd timeouts in the port"
c "python3 -c \"import sys;t=open('$T').read();e={b.split(chr(34))[1]:b for b in t.split('entry')[1:]};sys.exit(not('hakios-touch=3' in e['u'] and 'sheng-touch-hid=1' in e['u'] and 'hakios-touch=1' in e['t'] and all('hakios-touch' not in e[k] for k in ('o','p','i2'))))\"" "menu: u = touch 2+3 with sheng-touch-hid=1, t = touch 1, others none"
echo '== v23t SPI IPM math + read-only rules'
python3 $D/tests/mt6897_spi_ipm_test.py $D/package/Tb375fcTouchDiag.cpp | tail -1
echo '== v23w NT36532 report decoder + axis mapping'
python3 $D/tests/nt36532_report_test.py $D/package/Tb375fcTouchDiag.cpp | tail -1
echo '== v23w recorded IOHIDDevice ABI vs this kernel'
python3 $D/tests/hid_abi_check.py /root/stage2/UniXNU $H/stage2-out/payload-v23w/payload-kernel.macho $D/scripts/data/hid-device-abi.json | tail -1
echo '== v23w NativeHidInput = ShengHidInput 71a40e76 (unchanged)'
[ "$(sha256sum < $D/package/NativeHidInput.cpp | cut -c1-64)" = b876faa7b7962280b4080bf99c42f359419c6aef156aeebee71e18a20a8f9fd6 ] && echo PASS || echo FAIL
# v23w: raw report logging, SPI error context, the time-bounded finish wait; still read-only toward the IC.
TD=$D/package/Tb375fcTouchDiag.cpp
c "grep -q 'DUMP_FIRST = 20, DUMP_TOTAL_LINES = 2000, DUMP_LINES_PER_S = 20' $TD" "touch: first 20 reports in full, then changed ones at 20 lines/s, 2000 lines in all"
c "grep -q 'POINT_LEN = 120' $TD && grep -q 'THP_PEEK_OFF = 0x100' $TD && grep -q 'FWINFO_OFF = 0x78' $TD" "touch: point block 0x00..0x77, FWINFO +0x78, THP peek +0x100"
c "grep -q 'if (err_logged < 10)' $TD && grep -q 'STATUS1 %08x' $TD" "touch: the first 10 SPI errors logged with the controller state"
c "grep -q 'nanoseconds_to_absolutetime(20000000ull, &limit)' $TD && ! grep -q 'spin < 20000; spin++' $TD" "spi: finish wait bounded by 20 ms of uptime"
c "grep -q 'chunk_len > FIFO_BYTES - 2) chunk_len = 24' $TD" "spi: hakios-touch-chunk clamped, default 24"
c "! grep -v '^ *//' $TD | grep -q 'nvt_write\\|0x7FFF80\\|0x1FB43E' && [ \$(grep -c 'wr(gpio, 0x1' $TD) -eq 2 ] && grep -q 'if (rc && hw) {' $TD" "touch: IC writes only through NvtProtocol; GPIO60 written only in the gated hardware reset"
c "llvm-nm $K 2>/dev/null | grep -q ' [TtSs] _tb375fc_touch_probe\$' && strings $K | grep -q 'K-touch2: v23v report thread'" "kernel carries the v23w touch thread"
# v23w: NT36532 firmware host download (ShengNovatekTouch NvtProtocol.c unmodified), firmware outside Git, gated hardware reset.
N=$H/third_party/ui-compare/ShengNovatekTouch
c "cmp -s <(git -C $N show 3b44b1b:NvtProtocol.c) $D/package/NvtProtocol.c && cmp -s <(git -C $N show 3b44b1b:NvtProtocol.h) $D/package/NvtProtocol.h" "NvtProtocol.c/.h == ShengNovatekTouch 3b44b1b"
c "! grep -i -q 'flash\|erase' $D/package/NvtProtocol.c" "NvtProtocol.c: no flash/erase path (SRAM download only)"
c "! git -C $D ls-files | grep -q -i 'NvtFirmware\|novatek_ts\|\.bin\$' && ! git -C $D log --all --name-only --format= | grep -q -i 'NvtFirmware\|novatek_ts'" "device repo: no firmware or generated firmware source tracked, ever"
c "grep -q \"PIN = '42c29a9c82735ad6559faeffc06d2bc17c8b656df94fc225573588bd29399305'\" $D/scripts/gen-touch-firmware.py" "firmware pinned by sha256 (novatek_ts_fw_boe.bin)"
c "python3 -c \"import json,sys;r=json.load(open('$NL/build-report.json'));sys.exit(r.get('touch_firmware_sha256_prefix')!='42c29a9c82735ad6')\"" "display archive built with the pinned firmware"
c "llvm-nm $K 2>/dev/null | grep -q ' [SsDd] _native_touch_firmware\$' && llvm-nm $K | grep -q ' [TtSs] _nvt_download_firmware\$'" "kernel carries the firmware and nvt_download_firmware"
c "grep -q 'unsigned allow = 1, hw = 0, start = 0;' $D/package/Tb375fcTouchDiag.cpp" "defaults: download on, hardware reset off, Sheng start commands off"
c "grep -q 'if (fwinfo_ok(true, \"before\"))' $D/package/Tb375fcTouchDiag.cpp" "no download when the firmware already runs"
echo '== v23w bus adapter + NvtProtocol download on a simulated NT36532'
python3 $D/tests/nt36532_download_sim_test.py $D/package/Tb375fcTouchDiag.cpp $D/package /root/stage2/touch-fw/novatek_ts_fw_boe.bin | tail -8
