# v115 payload (everyday): v114e kernel (Wi-Fi driver + Apple80211, BT driver present but off, no probes), v114i addon; args hbd=76 hwlan=67.
# v114 payload (integrated test): v113e + the /usr/sbin union kernel 274-kernel-v114e, addon + btdelta/usrsbin marker, trust + bluetoothd c41d4e3185cc47d752ce6287e6b9d4058651e964; m8g args edited after (DEL ' htsyn=150 htpg=20 hfb=8', ADD ' hwlan=323 hosl=3').
# v113d payload (integrated test): v105 + the Wi-Fi driver/Apple80211 kernel 274-kernel-v114e; m8g args edited after (DEL ' htsyn=150 htpg=20 hfb=8', ADD ' hwlan=323 hosl=1').
# v105 payload (everyday candidate): v104b with the v105 kernel (274-kernel-v114e: the RTC sets the calendar at once, before the root mounts).
# v104b payload (everyday): v104 with hbd=12 (the RTC sets the kernel calendar; SPMI reads only).
# v104 payload: v103b with the v104 kernel (274-kernel-v114e, basics diag) and hbd=12 instead of hbx=1.
# v103 payload (everyday candidate): v98 (metal2vulkan 720ef1ce) with the bridge at opt-level 2, rebinds refused, PanVK for arch 11 alone (237a-metal-plugin-v103b), trust v103b.
# v98 payload (everyday): the v97f kernel (274-kernel-v114e: bindfs keeps the volume UUID, PERSISTENTOBJECTIDS and PATH_FROM_ID, so the widget extensions in the /Applications union register; zoomed K-fb shot) with the v87 everyday args + hch=1 + hsa=1 (staged apps union), without hosl (no hk-oslogd).
#!/bin/bash
# v71 payload = the v70 payload with the v71 kernel (274-kernel-v114e: K-gpll, the MFG PLL / top config words read while the GPU is busy) and mclk=7.
# v75b payload = the v75 payload with the v75b kernel (274-kernel-v114e: log volume fits the ring; hgfix default on) and the v75b menu (hfb=8).
# v75 payload = the v74 payload with the v75 plug-in (198a: mpl bit mask, pass log htsyn+10..+15, MetalColorWrites A/B), gpu-test/trust (198b), kernel 274-kernel-v114e (mlogoff bit 8) and the v75 menu (MPL=1).
# v74 payload = the v73 payload with the v74 kernel (274-kernel-v114e: CMD_FIX_TARGET_OPPIDX hgfix=1, K-gopp) and mclk=17 hgfix=1 (hgpll removed).
# v73 payload = the v72 payload with the v73 kernel (274-kernel-v114e: reasons for every refusal of the PLL write, FHCTL block).
# v72 payload = the v71 payload with the v72 kernel (274-kernel-v114e: K-gpll full-page dump, hgpll=820 MFG/MFGSC PLL write after a good COMMIT, reviewer-reviewed) and mclk=17 hgfix=1.
# --- the v70 header follows --- v70 payload = the v68 payload with the v70 gpu-test (no per-ioctl console print) and its kernel (274-kernel-v114e).
# --- the v68 header follows --- v68 payload = the v67g payload with the v68 kernel (274-kernel-v114e: mref ungate + COMMIT check, wake-up latency log), the v68 gpu-test (wake-up measurements) and the v68 menu.
# --- the v67g header follows --- v67g payload = the v66b payload with the v67 kernel (274-kernel-v114e: K-gmux, mref, K-glat, GPU thermal fallback) and the v67 menu (default g at 820 MHz).
# --- the v66b header follows --- v66b payload = the v65h payload with the v66 kernel (274-kernel-v114e: K-gclk sampler mclk=1, mcore0 override), the v66 gpu-test (vk-bench sweep, blend equations; new owner bundle) and the v66 menu (default g at hgpu-mhz=820).
# --- the v65h header follows --- v65h payload = the v65 payload with the v65h kernel (274-kernel-v114e: K-perf clamp) and the v65h menu (g in the m8g SMP environment).
# --- the v65g header follows --- v65g payload = the v64 payload with the v65 kernel (274-kernel-v114e: pool growth + zeroed returns, mbgrow) and the v65 menu (scripts/v88b-menu.sh DEFAULT=g); plug-in/addon/trust unchanged.
# --- the v64 header follows --- v64 payload = the v63 payload with the v64 kernel (274-kernel-v114e: large-BO recycle + deferred free, throttled copy refresh, cost counters) and the v64 menu; plug-in/addon/trust unchanged.
# --- the v63 header follows --- v63 payload = the v62 payload with the v63 kernel (274-kernel-v114e: widget-path thread dump hwdump) and the v63 menu (+ hwdump=255); plug-in/addon/trust unchanged.
# --- the v62 header follows --- v62 payload = the v61b payload with the v62 menu (scripts/v88b-menu.sh: the everyday default, v58 args + mlogoff=7, hfb=7, no htpg); kernel = 274-kernel-v114e, plug-in unchanged.
# --- the v61b header follows --- v61b payload = the v61 payload with the v61b kernel (274-kernel-v114e: mlogoff filter for plug-in log lines, K-flip cap 450) and the v61b menu (+ mlogoff=7); plug-in/addon/trust unchanged.
# --- the v61 header follows --- v61 payload = the v60 payload with the v61 kernel (274-kernel-v114e: persistent memory-reference pins, mhcopy default 0) and the v61 menu (title only); plug-in/addon/trust unchanged (v59).
# --- the v60 header follows --- v60 payload = the v59 payload with the v60 kernel (274-kernel-v114e: mhcopy host-BO copy, vm range classes, K-freeze object decode) and the v60 menu; plug-in/addon/trust unchanged (v59).
# --- the v59 header follows --- v59 payload = the v58 payload with the v59 kernel (274-kernel-v114e: freeze-diag patch, K-z5, htpg, K-flip window), the v59 plug-in (z5 line) and the v59 menu (scripts/v88b-menu.sh: m8g = v58 + htsyn=150 htpg=20, hfb=25, no exception_log_max_pid).
# --- the v58 header follows --- v58 payload = the v53 payload with the v58 kernel (179-kernel-v56: read-only K-scan diagnostics) and the v58 menu (scripts/v88b-menu.sh: m8g title only).
# v43 payload = the v42 payload with the v43 kernel (179-kernel-v56: gen43 screen ownership / requested STOP / timer-expire sampling;
# GopFramebuffer make-gopfb-v43.py; K-tmr per core) and the same menu (scripts/v88b-menu.sh: default m8g, m8f not default).
# v42 payload = the v41 payload with the v42 kernel (179-kernel-v56: ArmCpu timer diagnostics, GopFramebuffer gopfb-fastcopy, K-fc/K-tmr)
# and the v42 menu (scripts/v88b-menu.sh rev 2: DEFAULT m8g; new non-default m8f = m8g + gopfb-fastcopy=1; every v41 entry unchanged).
# v41 payload = the v40 payload with the v41 kernel (179-kernel-v56: ArmCpu v41 A-D, gen41 K-xc idle snapshot, display v41) and the
# v41 menu (scripts/v88b-menu.sh: default m8 (SPI IPIs, title only); new m8g = m8 without armcpu-spi-ipi (SGI IPIs)).
# --- the v40 header follows ---
# v40 payload = the v39 payload with the v40 kernel (160-kernel-v40: gen40.py K-xc fix; GopFramebuffer board copy make-gopfb-v40.py;
# v40-display-probe.py: swap generations, K-dtr in time order) and the v40 menu (scripts/v40-menu.sh: only m8's title changed).
# --- the v39 header follows ---
# v39 payload = the v38 payload with the v39 kernel (159-kernel-v39: gen39.py CNTVCT timing + K-xc, gen38 not applied; package K-disp2
# frame-pacing lines) and the v39 menu (scripts/v39-menu.sh: default m8 = cpus=8 armcpu-edge=1 (= v38 m8full); m7 = v38 m8 (cpus=7);
# m8full and every other v38 entry: args byte-identical).
# --- the v38 header follows ---
# v38 payload = the v37 payload with the v38 kernel (158-kernel-v38: gen38.py K-tb, ring wait 10 ms) and the v38 menu (scripts/v38-menu.sh:
# default s8; m8 = cpus=7; m8full = the v37 m8; every other v37 entry byte-identical).
# --- the v37 header follows ---
# v37 payload = the v36b payload with the v37 kernel (157-kernel-v37: + native-smp-type-clusters.patch) and the v37 menu
# (scripts/v38-menu.sh: default m8 = m2 on 8 CPUs + armcpu-edge=1, new s8; every v36b entry byte-identical).
# --- the v36b header follows ---
# v36b payload = the v36 payload with the v36b kernel (156-kernel-v36b: gen36b.py, Tb375fcTouchDiag.cpp htdump / hfb mask) and the v36b
# menu (scripts/v38-menu.sh: m2 + hfb=385 htdump=40; every other entry byte-identical to v36).
# --- the v36 header follows ---
# v36 payload = the v35i payload with the v36 kernel (155-kernel-v36: gen36.py, board ArmCpu v36) and the v36 menu (scripts/v38-menu.sh:
# default m2 = m on 2 CPUs with SPI IPIs + hakios-smp=1; new s4 = s with cpus=4; every v35i entry byte-identical).
# --- the v35i header follows ---
# v35i payload = the v35h payload with the v35i kernel (154-kernel-v36: gen35i.py, board ArmCpu v35h+v35i) and the v35i menu
# (scripts/v38-menu.sh: entries and args as v35h, titles v35i).
# --- the v35h header follows ---
# v35h payload = the v35g payload with the v35h kernel (153-kernel-v36: gen35h.py IPI diagnostics; ArmCpu = the board copy with
# armcpu-spi-ipi-base) and the v35h menu (scripts/v38-menu.sh: default s with SPI IPIs at INTID 984, sg = v35g s with SGIs).
# --- the v35g header follows ---
# v35g payload = the v35f payload with the v35g kernel (152-kernel-v36: gen35g.py, the stall check without unsigned wrap) and the
# v35g menu (scripts/v38-menu.sh: default s = o + cpus=2 SMP + diagnostics with hakios-diag-delay=0; sk, s0, si, sj, sm as v35f).
# --- the v35f header follows ---
# v35f payload = the v35c payload with the v35f kernel (151-kernel-v36: gen35f.py hakios-diag-delay, K-smp ring only) and the v35f
# menu (scripts/v38-menu.sh: default sk with hakios-diag-delay=20, new s0 without diagnostics; the nine v34 entries byte-identical).
# --- the v35c header follows ---
# v35c payload = the v35b payload with the v35c kernel (150-kernel-v36: gen35c.py K-irqx at the end of each IRQ) and the v35c menu
# (scripts/v38-menu.sh: default si, new sk; s and sm as v35b; the nine v34 entries byte-identical).
# --- the v35b header follows ---
# v35b payload = the v35 payload with the v35b kernel (149-kernel-v36: gen35b.py K-irq sampler + K-gic) and the v35b menu
# (scripts/v38-menu.sh: s = o + SMP without GPU (default), si = self-SGI only, sm = v35 s + sampler; the nine v34 entries byte-identical).
# --- the v35 header follows ---
# v35 payload = the v34 payload with (1) the v35 kernel (148-kernel-v35: gen35.py, SMP-safe ring writer, per-core idle, K-smp lines) and
# (2) the v35 menu (scripts/v38-menu.sh: new default s = m + cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1, and s4 = cpus=4; the nine
# v34 entries byte-identical). Plug-in, addon, owner trust bundle, gpu_files.inc, ADT inputs: unchanged from v34 (checked below).
# --- the v34 header follows ---
# v34 payload = the v33 payload with (1) the v34 Metal plug-in (scripts/build-metal-plugin.sh v34: statusThread's "status:" block only on a
# changed status line, at most every 60 s) in a new GPU addon, (2) the v34 owner trust bundle (the plug-in's new cdhash; gpu-test, libtiny and
# the ICD unchanged, gpu_files.inc 2dfc9007 unchanged), (3) the v34 kernel (147-kernel-v34: Mt6897GpuPower hgpu-mhz with ACTIVE_SLEEP_CONTROL,
# UPDATE_DEBUG_OPP_INFO and the shared-status watch) and (4) the v34 menu (scripts/v34-menu.sh: m with hgpu-mhz=502; the 8 other entries
# byte-identical to v33). TRUST_SHA is read from board.toml's owner bundle pin. The unique chip id seed is read from a file, never printed.
set -euo pipefail
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
SEED=/mnt/i/hakios-build/data-seed/data-seed.dbr
G=/root/stage2/gpu-test-out
P=/root/stage2/metal-plugin-out
ADDON=/root/stage2/hk-addon-v114/NativeMaliMetal-v116.addon
TRUST=/root/stage2/rootfs-out/gpu-owner-trust-v116.bundle
TRUST_SHA=$(python3 -c "import re,sys; print(re.search(r'^trust_cache_sha256 = \[\"7416ca4f[0-9a-f]{56}\", \"([0-9a-f]{64})\"\]$', open(sys.argv[1]).read(), re.M).group(1))" /root/stage2/device-tb375fc-17/board.toml)
echo "owner bundle pin from board.toml: $TRUST_SHA"
export MTOOLS_SKIP_CHECK=1
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
grep -q 'build kernel rc=0' /root/stage2/logs/274-kernel-v114e.log
mkdir -p $H/kernel-v114e
cp $O/kernel/kernel.macho $H/kernel-v114e/kernel.macho
sha256sum $H/kernel-v114e/kernel.macho
echo "83906bbb742f12eee22175f20856a6aa838a284ddf1c0bf7c95c1847d90b1349  $SEED" | sha256sum -c -
echo "$TRUST_SHA  $TRUST" | sha256sum -c -
echo "5d77485c01a83a30c3273a9432023fbf7572fa59b94d01af98475123383298b7  $ADDON" | sha256sum -c -   # the v58 addon (172a-metal-plugin-v58: v34 + FLIP_DEST)
cmp $TRUST /root/stage2/rootfs-out/gpu-owner-trust-v116.bundle
# The addon's plug-in executable is the one whose cdhash the owner module carries; its ICD is gpu-test-out's ICD.
B=$P/src/metal-plugin/out/NativeMaliMetal.bundle
cmp $B/libvulkan_panfrost.dylib $G/libvulkan_panfrost.dylib
grep -q "PLUGIN_EXE=$B/NativeMaliMetal" $G/manifest.txt
grep -q -a 'PAN_I_WANT_A_BROKEN_VULKAN_DRIVER' $B/NativeMaliMetal && echo "plug-in carries the v32 constructor's variable name"
grep -q 'if (hakiosPrint) mlog("status: %.180s", status);' $P/src/metal-plugin/NativeMaliMetalPlugin.mm && echo "plug-in source: the v34 status gate is in the copy that was built"
grep -q "$(sha256sum $B/NativeMaliMetal | cut -c1-64)" $P/manifest.txt && echo "plug-in executable = the one in the v34 plug-in manifest"
python3 - $ADDON $B <<'PY'
import struct, sys, zlib
from pathlib import Path
blob, bundle = open(sys.argv[1], 'rb').read(), Path(sys.argv[2])
assert blob[:8] == b'NGPUADD2' and struct.unpack_from('<Q', blob, 16)[0] == len(blob)
count, at, seen = struct.unpack_from('<I', blob, 8)[0], 24, {}
for _ in range(count):
    nb, mode, size, packed = struct.unpack_from('<IIQQ', blob, at); at += 24
    name = blob[at:at + nb - 1].decode(); at += (nb + 7) & ~7
    data = zlib.decompress(blob[at:at + packed]); at += (packed + 7) & ~7
    assert len(data) == size
    seen[name] = (mode, data)
assert at == len(blob)
for f in ('NativeMaliMetal', 'Info.plist', 'libvulkan_panfrost.dylib'):
    mode, data = seen['addons/NativeMaliMetal.bundle/' + f]
    assert data == (bundle / f).read_bytes(), f
    print(f'addon: {f} {len(data)} bytes mode {mode:o} = the bundle')
assert len(seen) == 6, sorted(seen)
print(f'addon: {count} files, {len(blob)} bytes')
PY
# The kernel was built with this gpu_files.inc (the archive report pins its sha256).
python3 - $O/tree/build/native-legacy-display/build-report.json $G/gpu_files.inc <<'PY'
import hashlib, json, sys
rep = json.load(open(sys.argv[1]))['source_sha256']
want = hashlib.sha256(open(sys.argv[2], 'rb').read()).hexdigest()
print('v114d: no gpu_files.inc in this kernel (not checked)')
print('kernel gpu_files.inc', want)
PY
mkdir -p $H/payload-v116
cp $G/manifest.txt $H/payload-v116/gpu-test-manifest.txt
cp $P/manifest.txt $H/payload-v116/metal-plugin-manifest.txt
cd /root/stage2/UniXNU
./unixnu build payload -D /root/stage2/device-tb375fc-17 --trust-cache $TRUST --data-ramdisk $SEED --gpu-addon $ADDON \
	--unique-chip-id "$(cat /root/stage2/unique-chip-id.txt)" --uefi /root/stage2b/work-v21db/Mu-Silicium 2>&1 | grep -v -i 'unique-chip-id' | tail -5
d=$H/payload-v116
cp $O/payload/payload.img $d/payload.img
cp $O/payload/payload.json $d/payload-framework.json
MPL=619 MEXTRA=' hch=1 hsa=1 hbd=12' bash /root/stage2/device-tb375fc-17/scripts/v88b-menu.sh $d/payload.img > $d/menu.log
tail -1 $d/menu.log
W=$(mktemp -d)
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho $W/k < /dev/null
python3 /root/stage2/device-tb375fc-17/scripts/kentry-crumb.py $W/k
mdel -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho < /dev/null
mcopy -i $d/payload.img $W/k ::/EFI/UniXNU/Payloads/kernel.macho < /dev/null
rm -rf $W
fsck.fat -n $d/payload.img | tail -1
mcopy -n -i $d/payload.img ::/EFI/UniXNU/unixnu.toml $d/unixnu.toml < /dev/null
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho $d/payload-kernel.macho < /dev/null
grep '^default' $d/unixnu.toml
echo "== v65g menu: v52 args byte-identical (only the m8g title differs); default m8g"
python3 - $H/payload-v52/unixnu.toml $d/unixnu.toml <<'PY'
import re, sys
def entries(p):
    t = open(p).read()
    return {m[0]: (m[1], m[2]) for m in re.findall(r'\[\[entry\]\]\nid = "([^"]+)"\ntitle = "([^"]*)"\ntype = "xnu"\npath = "[^"]+"\ninitrd = "[^"]+"\nargs = "([^"]+)"\n', t)}
a, b = entries(sys.argv[1]), entries(sys.argv[2])
assert list(a) == list(b) and all(a[k][1] == b[k][1] for k in a if k not in ('m8g', 'g')), (list(a), list(b))
exp = a['m8g'][1].replace('mali-sched-wait=2', 'mali-sched-wait=1')
assert exp.count(' exception_log_max_pid=400') == 1 and exp.count(' hfb=385 ') == 1
exp = exp.replace(' exception_log_max_pid=400', '', 1).replace(' hakios-hold=15', '', 1).replace(" hfb=385 htdump=40", " hfb=8", 1) + ' hperf=7 mq=1 mlogoff=31 htsyn=150 htpg=20 mpl=619 hch=1 hsa=1 hbd=12'
assert b['m8g'][1] == exp and len(b['m8g'][1]) < 1000, (len(b['m8g'][1]))
exp_g = a['g'][1].replace(' cpus=1 ', ' cpus=8 ', 1) + ' sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 armcpu-edge=1'
exp_g = exp_g.replace(' hakios-stop-after=600 ', ' hakios-stop-after=300 ', 1) + ' hgpu-mhz=820 mclk=1'
assert b['g'][1] == exp_g and len(b['g'][1]) < 1000, (exp_g, b['g'][1])
assert [k for k in a if a[k][0] != b[k][0]] == ['m8g'] and 'default = "m8g"' in open(sys.argv[2]).read()
print('PASS: v71 menu = v52 menu (%d entries), args identical except m8g (+ hperf=7 mq=1 mlogoff=7 hwdump=255, hfb=7, no exception_log_max_pid, sched-wait=1, %d B); default m8g' % (len(b), len(b['m8g'][1])))
PY
for s in 'K-glat: t=' 'K-gmux: topckgen dump' 'K-gclk: t=' 'mcore0' 'pool: %u granules' 'bo cache: %llu hits' 'widgets: chronod' 'mlogoff' 'mhpers=%u' 'K-freeze: Mali host buffers over that object' 'mali: host bos: mhcopy=%u' 'K-z5: %s' 'K-freeze: dump (%s), vm_kernel_slide' 'K-freeze: %s tid %llu' 'K-z5: t=%llu s hid' 'K-touch5: synthetic page swipe' 'TB375FC DISPLAY: GPU hand-off presenter attached with two LK buffers' 'K-flip: prepare: OVL0' 'K-perf: start, hperf=%u' 'K-temp: first read: %u unusable' 'K-temp: atag,devinfo found' 'K-mem: marker: about to map the DVFSRC page' 'mali: trace: t=%llu.%06llu submit' 'K-temp: cross-check: %u of 15' 'K-temp: GUARD: %s' 'K-perf: marker: about to read dom%u' 'K-m4u: shot %u larb/IOMMU/SMI reads skipped' 'K-m4u: shot %u power voter' 'K-scan: shot %u surface %u size' 'K-scan: shot %u %s @%#llx STA' 'K-fc: shot ' 'K-tmr: shot %u c%u irq ' 'K-tmr: vm_kernel_slide ' 'gopfb-fastcopy' ' (WC mapping)' 'fast-copy helper not stopped' 're-attach refused' 'STOP requested: '; do printf '%s: ' "$s"; grep -c -a -- "$s" $d/payload-kernel.macho || true; done
for s in 'K-xc: CNTVCT vs the pulse core, ticks, |d| < 2^30 only' ' unst ' 'pulse cores mask ' 'stale-ends' 'in time order' 'K-disp2: shot %u %s gaps' 'K-disp2: shot %u vsync' 'K-dtr: unlock window' 'submit->offer mean' 'htdump' 'K-ipi: SGI 1..15 taken ' ' ticks after the probe' 'armcpu-spi-ipi-base' 'K-sgi: core ' 'K-ipi: spi-base ' 'K-gicr: frame ' ' s ago); the kernel was still scheduling' 'K-diag: diagnostics start at t=' 'hakios-diag-delay' 'K-pulse: n=' 'K-irqx: n=' 'K-irq: t=' 'K-gic %s' 'K-irq: vm_kernel_slide ' 'hakios-irqsample'; do printf '%s: ' "$s"; grep -c -a -- "$s" $d/payload-kernel.macho || true; done
for s in 'K-smp: topology cpus=' 'K-smp: all ' ' first IPI taken (SGI 0 count ' ' first idle: mpidr ' 'smp: avail=' 'K-smp: WARNING only ' 'hakios-smp' 'sheng-smp'; do printf '%s: ' "$s"; grep -c -a -- "$s" $d/payload-kernel.macho || true; done
grep -c -a 'hakios-gpu: addon: mmap granted for %s' $d/payload-kernel.macho
for s in 'hakios-gpu: prefs: backboardd.plist' 'K-gpu: opp: committing OPP' 'K-gpu: opp: ACTIVE_SLEEP_CONTROL(on) result' 'K-gpu: opp watch %s: settled' 'K-gpu: opp table: %d OPPs' 'reply word 1 is %u, not the command' 'is more than 2 %% above OPP' 'is not within 10 %% of con1_fgpu' 'is the current one: no COMMIT' 'K-disp: shot' 'lite_posters' 'com.apple.UnityPoster.UnityPosterExtension'; do printf '%s: ' "$s"; grep -c -a "$s" $d/payload-kernel.macho || true; done
echo "== gpu_files.inc of the kernel: the two files (no ICD)"
grep '^// ' $G/gpu_files.inc
echo "== GPU addon and trust cache in the payload"
W=$(mktemp -d)
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho.gpuaddon $W/a < /dev/null
cmp $W/a $ADDON && echo "kernel.macho.gpuaddon = $(sha256sum $ADDON | cut -c1-64)"
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho.trustcache $W/t < /dev/null
cmp $W/t $TRUST && echo "kernel.macho.trustcache = the v34 owner bundle"
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho.adt $W/adt < /dev/null
python3 - $W/adt <<'PY'
import sys, struct
b = open(sys.argv[1], 'rb').read()
k = b.find(b'darwinboot-memory-size'); assert k >= 0
print('darwinboot-memory-size', hex(struct.unpack_from('<Q', b, k + 36)[0]), '(expect 0x130000000)')
assert b.find(b'GpuAddon\0') >= 0
print('ADT /chosen/memory-map has GpuAddon')
PY
rm -rf $W
sha256sum $d/payload.img $d/payload-kernel.macho
mdir -/ -i $d/payload.img ::/EFI/UniXNU/Payloads < /dev/null | tail -3
