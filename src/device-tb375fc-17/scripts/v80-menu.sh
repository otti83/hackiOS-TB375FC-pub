#!/bin/bash
# HakiOS v79: v78 menu; m8g mpl default 233 = 1+8+32+64 + 128 (shader diagnostics); MPL=489 adds 256 (the draws of fixed_frag_lph_cph left out: timing only).
# HakiOS v78: v77 menu; m8g mpl default 105 = 1 pass log + 8 image log + 32 display-surface shadows (no sRGB twin) + 64 GPU time of the big passes.
# HakiOS v77: v76 menu; m8g mpl default 41 (pass log + image log + display-surface shadows); the v76 baseline is MPL=9.
# HakiOS v76: v75b menu; m8g mpl default 9 (pass log + image log); v76o = MPL=25 (+ metal2vulkan opt-ins: Unknown usage without storage, DontCare store discarded).
# HakiOS v75b: v75 menu, hfb=8 (one K-fb thumbnail, synth+60 s); the kernel prints K-z5 every 15 s, K-flip per frame in synth+10..+31, at most 330 pl: lines, GPU OPP held by default (hgfix).
# HakiOS v75: v74 menu, hgfix off; m8g: mlogoff=15 (only the plug-in's pl: pass-log lines), mpl=$MPL (1 = pass log in htsyn+10..+15 s; 3 = + MetalColorWrites (no rounding emulation); 4 = + skip post-processing draws), mclk=1.
# HakiOS v74: v73 menu with mclk=17 hgfix=1 (K-gclk + K-gopp, CMD_FIX_TARGET_OPPIDX after the COMMIT; hgpll removed); MMHZ sets the m8g clock (v74h: 1142).
# HakiOS v73: v72 menu unchanged (mclk=15 hgpll=820); the kernel logs every refusal of the PLL write.
# HakiOS v72: v71 menu with mclk=15 (K-gpll full-page dump) and hgpll=820 (both MFG PLLs to 820 MHz after a good COMMIT, voltage in place) in entry g and m8g.
# HakiOS v71: v70 menu with mclk=17 hgfix=1 (K-gpll: the MFG PLL / top config words read while the GPU is busy); v70: v69 menu (the gpu-test of v70 has the per-ioctl console print off); v69: v68 menu (entry g with the vk-bench profiler); v68: v67 + GWFI0=1 (entry g with wfi=0); v67: m8g = the paging repro + mclk=3 (MEXTRA from the environment adds mref=..); g = gpu-test + vk-bench, GMHZ / GEXTRA, mclk=3; v66: m8g = v64 args + mclk=1; g = gpu-test + vk-bench in the m8g SMP environment, GMHZ (default 820) and GEXTRA from the environment, mclk=1; v65h: v65 + the g entry in the m8g SMP environment (cpus=8 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 armcpu-edge=1); v65: v64 + the home-paging repro in m8g (no hwdump), g = gpu-test at 820 MHz for 300 s (GEXTRA adds boot-args to g), DEFAULT=g for the A/B payloads; v64: the v63 menu (the fixes are the kernel's defaults mbcache=1 mhrefus=8000); v63: the v62 menu + hwdump=255; v62: the everyday default: v58 args + mlogoff=7, hfb=7 (K-fb at synth-10/+3/+15 s), no repro swipes (htsyn stays 240); v61b: the v61 menu + mlogoff=7; v61: the v60 menu, title only (the fix is the kernel's mhpers default 1, mhcopy default 0); v60: the v59 menu, title only (the fix is the kernel's mhcopy default 1); v59: the v58 menu + the unattended home-screen paging repro (htsyn=150 htpg=20; hfb=25; exception_log_max_pid dropped for the 1000 B budget).
# HakiOS v58: the v57q menu (m8g = sched-wait=1 + mq=1 + hperf=7), only the title of m8g changed: the everyday default. Args byte-identical to v57q.
# HakiOS v57q: the v57 menu with mq=1.
# HakiOS v57: the v56 menu, defaults unchanged (sched-wait=1, hperf=7); the new plug-in knobs mq / mpl are off.
# HakiOS v56: the v55r menu, DEFAULT m8g with mali-sched-wait=1 (v55w) and hperf=7; K-mem / GPU trace diagnostics are in the kernel.
# HakiOS v55r: the v55q menu (DEFAULT m8g hperf=7), only the title.
# HakiOS v55q: the v55p menu (DEFAULT m8g hperf=7), only the title.
# HakiOS v55p: the v55 menu with the DEFAULT m8g hperf=7 (prime at ~75 % only if the in-run LVTS check validates).
# HakiOS v55: v54b menu, m8g title only (hperf=3: the decode is logged, not yet validated against the device).
# HakiOS v54b: v54 menu, only the title of m8g.
# HakiOS v54: v53c menu, only the title of m8g (hperf=3 unchanged; hperf bit 2 = prime domain, no thermal guard in this build).
# HakiOS v53c: v53b menu, only the title of m8g (hperf=3 now requests ~75 % of the maximum; no DVFSRC, no domain 2).
# HakiOS v53b: v53 menu, DEFAULT m8g hperf=3 (domains 0 and 1, no prime, no DRAM request).
# HakiOS v53: v52 menu, DEFAULT m8g + hperf=15; every other entry args-identical.
# HakiOS v52: v51 menu, DEFAULT m8g + sheng-fb-flip=1 (double buffer, OVL flip); every other entry args-identical.
# HakiOS v51: v50 menu, DEFAULT m8g + sheng-fb-gpu=1 (GPU hand-off presenter attached by the board package); every other entry args-identical.
# HakiOS v50: v49 menu, only the title of the DEFAULT entry m8g changed (args byte-identical). Display K-m4u read-only diagnostics.
# HakiOS v49: v48 menu, only the title of the DEFAULT entry m8g changed (args byte-identical). Display read-only scanout diagnostics (K-scan).
# HakiOS v48: v47 menu + non-default m8v = m8g with sheng-vsync=120. DEFAULT m8g (vsync published at 60 Hz by the v48 display).
# HakiOS v47: v46 menu without m8f; DEFAULT m8g with hgpu-mhz=820 (OPP 36 sign-off), 300 s.
# HakiOS v46: v45 menu + non-default m8f = m8g + gopfb-fastcopy=1 (single-thread NEON copy, confirmed WC). DEFAULT m8g 300 s.
# HakiOS v45: v44 menu without m8t (its spacing is now the touch driver default, htwait); DEFAULT m8g 300 s.
# HakiOS v44: v42 menu without m8f; DEFAULT m8g with hakios-stop-after=300; new m8t = m8g + htspin=1. notes/cpu/v44-build.md.
# HakiOS v42 (UniXNU-Build): v41 menu with DEFAULT m8g (8 CPUs, SGI IPIs; v41g ran 600 s clean) + the new non-default m8f = m8g +
#   gopfb-fastcopy=1 (board GopFramebuffer v42: confirmed write-combining scanout taken over from the console and the thumbnail reader,
#   NEON copy in 4 row bands on 4 threads). m8 (SPI IPIs), m8g and every other entry byte-identical (args and titles). notes/cpu/v42-build.md.
# HakiOS v41 (UniXNU-Build): v40 menu + the entry m8g (= m8 without armcpu-spi-ipi=1 armcpu-spi-ipi-base=984: IPIs as SGIs through
#   ICC_SGI1R_EL1, which ArmCpu v41 C really writes now); default stays m8 (SPI IPIs); m8's title only; every other entry identical.
# HakiOS v40 (UniXNU-Build): v39 menu, only the title of the DEFAULT entry m8 changed (args byte-identical).
# HakiOS v39 (UniXNU-Build): v38 menu with the DEFAULT entry m8 = 8 CPUs (cpus=8 armcpu-edge=1, the args of v38's m8full, which ran 600 s
#   clean in v38f); v38's m8 (cpus=7) is now m7; m8full stays (same args as m8); s8 and every other entry keep their v38 args byte for byte.
# HakiOS v38 (UniXNU-Build): diagnostics for the prime core's counter offset (kernel gen38.py: K-tb lines). DEFAULT s8 (o on 8 CPUs, no
#   GPU) so core7 is observed. m8 is now cpus=7 (as v37m, the prime core left out: its CNTVCT is ~4,874 s behind); m8full = the v37
#   m8 (cpus=8), not default. Every other v37 entry byte-identical. notes/cpu/v38-build.md.
# --- the v37 header follows ---
# HakiOS v37 (UniXNU-Build): all eight cores. The kernel adds FFT-infra/UniXNU-sm8250-common native-smp-type-clusters.patch
#   (MAX_CPU_CLUSTERS 2, __ARM_AMP__, Edge-scheduler defaults: UI buckets prefer the P cluster), so cpu4..7 (A715, cluster-type P in
#   our DT) form a second processor set. New DEFAULT m8 = m2 with cpus=8 + armcpu-edge=1 (ArmCpu calls ml_cpu_init_completed once
#   every core is up: the Edge matrix and the default P preferences); new s8 = s4 with cpus=8 + armcpu-edge=1. Every v36b entry
#   byte-identical (args and titles). notes/cpu/v37-build.md.
# --- the v36b header follows ---
# HakiOS v36b (UniXNU-Build): v36 run 1 (m2) ran 600 s but the 512 KiB pmsg ring lost t=40..540 s (no plug-in st/ctc lines, shots
#   0..7 gone). DEFAULT m2 now also carries hfb=385 (thumbnails 0, 7 and 8 only: t=230, 440, 540 s; was all 9) and htdump=40 (raw
#   touch report dump lines, was 400) (kernel v36b: Tb375fcTouchDiag.cpp knobs; defaults unchanged). Every other entry byte-identical
#   to v36. notes/cpu/v36b-build.md.
# --- the v36 header follows ---
# HakiOS v36 (UniXNU-Build): v35i run 1 (s) ran 600 s with working SMP (2 CPUs, SPI IPIs at INTID 984/985). New DEFAULT m2 = v34's m
#   (GPU composition) + cpus=2 sheng-smp=1 armcpu-self-ipi=1 armcpu-spi-ipi=1 armcpu-spi-ipi-base=984 hakios-smp=1 (light SMP
#   diagnostics: no hakios-irqsample, so no K-irq/K-irqx/K-pulse lines and no self-SGI probe). New s4 = s with cpus=4 (all four
#   A510; the board ArmCpu v36 serializes the IPI SPI configuration). m, s and the other entries byte-identical to v35i.
#   notes/cpu/v36-build.md.
# --- the v35i header follows ---
# HakiOS v35i (UniXNU-Build): as v35h (default s = SPI IPIs at INTID 984, sg = SGI IPIs), with the v35i kernel: the board ArmCpu counts
#   and ends SGI 1..15 instead of panicking, and the K-sgi probe sends SGI 0 only and measures how late it arrives
#   (notes/cpu/v35i-build.md). Entries, args and defaults unchanged from v35h apart from the titles.
# --- the v35h header follows ---
# HakiOS v35h (UniXNU-Build): v35g run 1 had both CPUs online but no IPI ever taken (ICC_SGI1R_EL1 self-SGIs never pending). DEFAULT s
#   now uses ArmCpu's SPI IPIs: armcpu-spi-ipi=1 armcpu-spi-ipi-base=984 (INTIDs 984..991: the top 8 of this GIC's 992, no device in
#   the vendor DT above INTID 943; board copy of ArmCpu, patches/armcpu/make-armcpu-v35h.py). New sg = v35g's s (SGI IPIs) with the
#   v35h IPI diagnostics. sk, s0, si, sj, sm as v35g. The nine v34 entries byte-identical. notes/cpu/v35h-build.md.
# --- the v35g header follows ---
# HakiOS v35g (UniXNU-Build): the ~1 s stops of v35..v35d were a false stall detection (kernel gen35g.py: unsigned wrap of
#   now - hk_last_progress when the K-smp topology line was written inside the pulse; notes/cpu/v35g-build.md). DEFAULT is s again:
#   o + cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1 with hakios-diag-delay=0 (diagnostics from the start).
#   sk, s0, si, sj, sm as v35f (sk/si/sj/sm keep hakios-diag-delay=20). The nine v34 entries byte-identical.
# --- the v35f header follows ---
# HakiOS v35f (UniXNU-Build): v35c (si) and v35d (sk) stopped ~1 s after K11 like v35/v35b; v35e (u, same kernel, no diagnostic
#   arguments) booted on (notes/cpu/v35f-build.md). The diagnostic entries now add hakios-diag-delay=20 (kernel gen35f.py): every
#   diagnostic starts 20 s after the pulse start, with a K-diag line. DEFAULT sk (o, cpus=1, no ArmCpu SMP argument, diagnostics from
#   20 s): stopping at ~1 s again = not the diagnostics; stopping right after K-diag = the diagnostics. New s0 = the same o (stall 150,
#   sheng-lite=2) with no diagnostic argument at all. si, s, sj, sm as v35c plus the delay. The nine v34 entries byte-identical.
# --- the v35c header follows ---
# HakiOS v35c (UniXNU-Build): v35b run 1 (s, no GPU) stopped like v35: the first IRQ (timer 27) was taken inside ArmCpu's enableGic and
#   no IRQ entry was seen again (logs/stage2b-v35b-run1, notes/cpu/v35c-build.md). The kernel adds K-irqx lines at the END of each IRQ.
#   New DEFAULT si (o + cpus=1 + armcpu-self-ipi=1 + diagnostics): the boot CPU alone, with the self-SGI. New sk = the same without the
#   self-SGI (only the v35 kernel changes and the diagnostics, ArmCpu as in v34). sj = sk with hakios-idle=0 (spinning idle, as s has).
#   s and sm as v35b. The nine v34 entries byte-identical. Run order: si -> (stops) sk; (passes) sj -> s.
# --- the v35b header follows ---
# HakiOS v35b (UniXNU-Build): after v35 run 1 (entry s = m + SMP stalled right after ArmCpu's cpu1 nub started, together with the GPU
#   OPP flow; logs/stage2b-v35-run1, notes/cpu/v35b-build.md) the variables are separated. The nine v34 entries are byte-identical.
#   s  (DEFAULT) = o (launchd + CPU-drawn UI; no touch, no Mali/GPUEB) with stall 150 + cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1
#                  hakios-irqsample=1: SMP without the GPU bring-up that was running when v35 stalled.
#   si = the same o with cpus=1 (no secondary core) + armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1: only the boot CPU's self-SGI,
#        the one other thing v35 s did for the first time.
#   sm = v35's s (m + cpus=2 + the SMP args) + hakios-irqsample=1: the v35 run again with the IRQ-entry sampler.
#   hakios-irqsample=1 (kernel gen35b.py): K-irq lines from the IRQ entry (interrupted PC, thread, preemption level, ArmCpu state) that no
#   thread can starve, and K-gic dumps at the ADT's GIC address. v35's s4 is gone (not to be run).
# --- the v35 header follows ---
# HakiOS v35 (UniXNU-Build): v34 + two SMP entries (notes/cpu/smp-plan.md, notes/cpu/v35-build.md); m and the 8 other v34 entries are
#   byte-identical (args and titles; checked by mk-v35.sh). s (the new DEFAULT) = m with cpus=NCPU (default 2) sheng-smp=1
#   armcpu-self-ipi=1 hakios-smp=1; s4 = the same with cpus=4 (all four A510 cores). Only the E cluster (MPIDR 0x000..0x300) is used:
#   the P cores need MAX_CPU_CLUSTERS 2 (a kernel change, stage 3 of the plan). DEFAULT=m gives the v34 menu default back.
# HakiOS v34 (UniXNU-Build): v33 with only m changed: hgpu-mhz=502 (default MHZ; v33's run had 1 = read only) and the title. The v34 kernel
#   (Mt6897GpuPower.cpp) first takes the GPU out of DVFS_SLEEP (CMD_ACTIVE_SLEEP_CONTROL on), then COMMITs OPP 52 and watches the shared
#   status (notes/gpu/v34-build.md). Entries g, u, t, o, p, i2, r, w: args and titles byte-identical to v33 (checked by mk-v34.sh).
# HakiOS v33 (UniXNU-Build): v32 + the new DEFAULT entry m = u (launchd, touch, synthetic swipe htsyn, fb thumbnails hfb) with backboardd /
#   SpringBoard compositing on the GPU through Ken-u/MaliMetal's NativeMaliMetal plug-in (notes/gpu/v33-build.md): mali=8 (Ken-u/Mali m1:
#   MaliService registered without the m3/m3b self-tests), mali-metal=1 (AGXAccelerator), sheng-gpu-addon=1 (the bundle over
#   /System/Library/Extensions; hakios-gpu-exec's mmap grant stays open for launchd's children and, v33, the render server's framebuffer
#   preferences are written), mali-sched-wait=2 (the plug-in delivers "scheduled" only when the GPU has finished, so the display's CPU copy
#   does not race the GPU: MaliMetal docs/notes.zh-CN.md, Orange Pi 5 d33/d34), mali-oom=1 (HakiOS patch 2 tiler OOM answer, as g since v30),
#   mali-ycbcr-filter=device (MaliMetal / EVB10 board.toml: the wallpaper's YCbCr sampling by the device's filter), hgpu-mhz=MHZ (v33
#   Mt6897GpuPower.cpp: GPUEB CMD_COMMIT of the fastest OPP at or below MHZ; default 700). To stay below 1000 bytes, m carries sheng-lite=2
#   (v33 BootWatchdogPolicy.c: the lite list plus the same four posters) instead of sheng-lite=1 + sheng-disable-jobs=<the four posters>.
#   Entries g, u, t, o, p, i2, r, w: args byte-identical to v32 (titles unchanged).
# HakiOS v32 (UniXNU-Build): v31 with the Metal plug-in rebuilt (a constructor sets PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1, so PanVK makes
#   the v11 device in every Metal client; notes/gpu/v32-build.md). Only the title of g changes; every entry's args are byte-identical to v31.
# HakiOS v31 (UniXNU-Build): v30 + the Metal stage in entry g (plan notes/gpu/metal-stage-plan.md): g = v30 g without the
#   sheng-disable-jobs list (launchd does not run in g; room for the new args) + mali-metal=1 (Ken-u/Mali publishAccelerator: AGXAccelerator,
#   an IOAcceleratorES with MetalPluginName NativeMaliMetal) + sheng-gpu-addon=1 (UniXNU zzy-native-gpu-addon-mount.patch: the payload's
#   GPU addon = MaliMetal's NativeMaliMetal.bundle to /private/var/ngpu/addons, union-mounted over /System/Library/Extensions). gpu-test then
#   finds both and runs the plug-in's nmm_selftest (MaliMetal usertest/gpu_test.c:305-361). Entries u, t, o, p, i2, r, w: args
#   byte-identical to v30.
# HakiOS v30 (UniXNU-Build): v29 + boot-arg mali-oom=1 in entry g only (HakiOS Mali patch 2 item 12: tiler OOM requests answered as
#   Panthor does, polled; the v30 kernel also starts with memattr index 1 = 0x8f and adds "hakios-diag cs"). Entries u, t, o, p, i2, r, w:
#   args byte-identical to v29 (and v26).
# HakiOS v29 (UniXNU-Build): v28 + boot-arg mali-diag=1 in entry g only (HakiOS Mali patch 2 acts on the "hakios-diag" lines of the v29
#   vk_test diagnostics, scripts/patch_vk_test_v29.py). Entries u, t, o, p, i2, r, w: args byte-identical to v28 (and v26).
# HakiOS v28 (UniXNU-Build): v27 with the PanVK ICD in the GPU test: entry g (default) is v27's g (o + stall 150 + mali=7 + hakios-gpu-exec=1);
#   the kernel now also writes /private/var/evb10/libvulkan_panfrost.dylib (Mesa 26.3.1 PanVK, scripts/build-gpu-test.sh ICD=panvk), so
#   vk-test goes past the ICD dlopen. Only the titles change from v27-menu.sh; every entry's args are byte-identical to v27.
# HakiOS v27 (UniXNU-Build): v26 + the TEST entry g (default of this GPU-test payload) = o + mali=7 + hakios-gpu-exec=1: the kernel writes the
#   owner's gpu-test (Ken-u/MaliMetal ed4d549 usertest, ICD=none) to /private/var/evb10 of the Data volume and runs it as init (no
#   launchd, no UI; its lines go to /dev/console = pmsg); the run ends with the STOP (600 s) + PSCI reset. g leaves out the touch args of u.
#   Entries u, t, o, p, i2, r, w: byte-identical args to v26 (only the default changes: DEFAULT=u gives v26's menu default).
# HakiOS v26 (UniXNU-Build): v25 with Ken-u/Mali + patch 1 started at mali=2 instead of hgpu=1. Was v25: v24 + per-transfer SPI retry in the touch download. Was v24: v23x + hgpu=1 in entry u (GPU power probe; the swipe now defaults on). Was v23x: as v23w with flipy=1 default and, in entry u, htsyn=240 (synthetic upward swipes at 240 s and 360 s, framebuffer thumbnails),
#   NT36532 point reports decoded, published to ShengHidInput NativeHidInput through native_touch_*; SiriusHidProbe starts the
#   combined keyboard+touch device), STOP 600 as o. Axis overrides: EXTRA="hakios-touch-swap=0 hakios-touch-flipx=1 ...".
# HakiOS v23t (UniXNU-Build): v22 + entry t (default) = o + hakios-touch=1 (touch stage 0+1 read-only diagnostics,
#   package/Tb375fcTouchDiag.cpp) with hakios-stop-after=300. Entries o/p/i2/r/w as v22.
# HakiOS v22 (UniXNU-Build; v21 + the wallpaper posters off by launchd label (UniXNU alioth precedent: sheng-lite there disables
# AegirPoster/KaleidoscopePoster), entry p keeps them on; the fixed battery is in the kernel, hakios-battery=0 turns it off).
# v21: v19 was: v18d plus the GOP display, the AppleKeyStore stand-in, crash visibility and the
# in-kernel skip-setup/launch policy. Only unixnu.toml changes.
#   v19-menu.sh PAYLOAD.img                  (the device menu, default entry o = resume the persistent Data store)
# UI args (o and i2; UniXNU-sirius ac0c900 / UniXNU-qemu 97b75b1 board.toml kernel_args): exception_log_max_pid=400 (DEVELOPMENT
#   exception lines), offline-mobile-graphics-load/-client, offline-legacy-* (GopFramebuffer on the GOP: register, phase 4 under
#   /arm-io, gop, unit-scale 2, pm, validate, transfer, cpu-present), sheng-vsync=60, offline-key-events=1 sheng-aks=1 sheng-aks-sls=3
#   (AppleKeyStoreState), sirius-skip-setup=1 (BootWatchdogPolicy.c writes the purplebuddy/SpringBoard prefs before launchd),
#   validation_disables=0x10, kt_fixed_zones=120, ml-timeout-lock-panic-scale=40, -no_slto_panic. JOBS="a,b" adds
#   sheng-disable-jobs=a,b (empty by default: only jobs proven harmful on this board go there).
# v18d: entry i = o + sheng-data-reset=1 ("Install and boot": RamBlock makes the blank Data store Fresh and read-write; without it a
#   blank store stays state 1 and every Data write is refused, the v18c flood). Boot i ONCE; later boots use o (resume the store).
#   i and o carry hakios-ufs-fail-stop=1: the first I/O or Data-store failure ends the boot 5 s later (panic -> PSCI).
#   DEFAULT=i|o|r|w UFS=7|6|0 EXTRA="..." STOP=300 HOLD=15 STALL=45 v18-menu.sh PAYLOAD.img   (QEMU copies; UFS applies to o)
# The board's args (... cpus=1 ... hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150; no rd=md0 since v18) become
#   o: ... wfi=1 hakios-stall=45 hakios-stop-after=300 hakios-hold=15 hakios-idle=1 hakios-ufs=7 hakios-root-unverified=1
#      data-persist=2 sheng-no-lc=1
#      The root is /chosen/root-matching (OS 04769D26-...): Mt6897Ufs publishes the SHNGROOT windows first; the OS and SystemOS
#      volumes authenticate by UUID only (R3 development stage); SystemOS is union-mounted over /, the Data seed (NativeRamBlock,
#      persistent store window at the end of `hakios`, the only writable range) goes on /private/var, then the IPSW's launchd.
#      sheng-no-lc=1: launch constraints off (zzyc-owner-skip-launch-constraints), as the reference boards.
#   r: v17's R2 diagnostics (hakios-ufs=6). With the v18 kernel and ADT the root is still chosen by UUID, and mode 6 never
#      authenticates a window, so this entry ends in "rootvp not authenticated after mounting" -> panic -> PSCI to Android after its
#      window logs. A real v17 fallback is the v17 image itself (loader-payload-boot_a-full-v17.bin).
#   w: the v12 long idle run with no storage driver (no root appears: ends with the root wait panic -> PSCI).
set -euo pipefail
IMG=$1
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" "${EXTRA:-}" "${STOP:-600}" "${HOLD:-15}" "${STALL:-45}" "${UFS:-7}" "${JOBS-com.apple.WallpaperKit.CollectionsPoster,com.apple.WatchFacesWallpaperSupport.KaleidoscopePoster,com.apple.NanoUniverse.AegirProxyApp.AegirPoster,com.apple.UnityPoster.UnityPosterExtension}" <<'PY'
import os, re, sys
src, dst, extra, stop, hold, stall, ufs, jobs = sys.argv[1:9]
t = open(src).read()
m = re.search(r'\[\[entry\]\]\nid = "xnu"\ntitle = "[^"]*"\ntype = "xnu"\npath = "([^"]+)"\ninitrd = "([^"]+)"\nargs = "([^"]+)"\n', t)
assert m, 'xnu entry not found'
path, initrd, args = m.groups()
assert 'hakios-ufs' not in args and 'rd=md0' not in args and 'hakios-hold' not in args and 'hakios-idle' not in args, args
assert ' hakios-panic-reset=0' in args and ' hakios-stop-after=150' in args and ' hakios-stall=45' in args, args
assert ' wfi=0' in args and ' cpus=1' in args, args
base = args.replace(' hakios-panic-reset=0', '').replace(' hakios-stall=45', f' hakios-stall={stall}').replace(' wfi=0', ' wfi=1')
run = lambda s: base.replace(' hakios-stop-after=150', f' hakios-stop-after={s} hakios-hold={hold}') + ' hakios-idle=1'
o_args = run(stop) + f' hakios-ufs={ufs} hakios-root-unverified=1 data-persist=2 sheng-no-lc=1 hakios-ufs-fail-stop=1' + (' ' + extra if extra else '')
ui = ('exception_log_max_pid=400 offline-mobile-graphics-load=1 offline-mobile-graphics-client=1 offline-legacy-register=1 '
      'offline-legacy-phase=4 offline-legacy-gop=1 offline-legacy-unit-scale=2 offline-legacy-pm=1 offline-legacy-validate=1 '
      'offline-legacy-transfer=1 offline-legacy-cpu-present=1 sheng-vsync=60 offline-key-events=1 sheng-aks=1 sheng-aks-sls=3 '
      'sirius-skip-setup=1 sheng-lite=1 validation_disables=0x10 kt_fixed_zones=120 ml-timeout-lock-panic-scale=40 -no_slto_panic')
p_args = o_args + ' ' + ui   # v22 entry p: the posters as in v21
if jobs:
    assert re.fullmatch(r'[A-Za-z0-9.,-]+', jobs) and len(jobs) < 200, jobs   # BootWatchdogPolicy.c jobs[200]
    ui += ' sheng-disable-jobs=' + jobs
o_args = o_args + ' ' + ui
i_args = o_args + ' sheng-data-reset=1'
u_args = o_args + ' hakios-touch=3 sheng-touch-hid=1' + os.environ.get('UX', ' mali=2')
assert len(u_args) < 1000, len(u_args)
# v27: g = o (with the UI args: the display probe is what starts Mali, LegacyDisplayProbe.cpp mali_start) + Mali to MaliService (m3, m3b,
# serviceRegister) + the GPU test as init. No touch args. STOP stays the o value (600 s by default).
# reviewer review: g gets a 150 s stall (gpu_test.c can wait up to 120 s on job timeouts with few log lines); STOP/WDT unchanged.
g_args = o_args.replace(f' hakios-stall={stall} ', ' hakios-stall=300 ', 1) + ' mali=7 hakios-gpu-exec=1 mali-diag=1 mali-oom=1'   # v29: mali-diag=1; v30: mali-oom=1; v31: stall 300 (reviewer v31 review 7)
assert ' hakios-stall=300 ' in g_args, g_args
# v31: launchd does not run in g, so its job list goes; the Metal args come in its place (g is 994 bytes in v30, the limit is 1000).
if jobs:
    assert g_args.count(' sheng-disable-jobs=' + jobs) == 1, g_args
    g_args = g_args.replace(' sheng-disable-jobs=' + jobs, '', 1)
g_args += ' mali-metal=1 sheng-gpu-addon=1'
# v65h: the validation entry in the m8g environment: 8 CPUs, SMP, edge IPIs, display flip (the v65g run died in K-perf on cpus=1); the g entry keeps gpu-test as init (mali=7), no touch, no window server
g_args = g_args.replace(' cpus=1 ', ' cpus=8 ', 1) + ' sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 armcpu-edge=1'
if os.environ.get('GWFI0'): assert g_args.count(' wfi=1 ') == 1; g_args = g_args.replace(' wfi=1 ', ' wfi=0 ', 1)   # v68: idle cores spin instead of WFI (the wake-up latency A/B)
g_args = g_args.replace(f' hakios-stop-after={stop} ', ' hakios-stop-after=300 ', 1) + ' hgpu-mhz=' + os.environ.get('GMHZ', '820') + ' mclk=1' + os.environ.get('GEXTRA', '')   # v65: the page-size A/B (vk-bench at 820 MHz, 300 s)
assert len(g_args) < 1000 and ' hakios-stop-after=300 ' in g_args and 'hakios-touch' not in g_args, len(g_args)
# v33: m = u with the GPU compositing args; the poster list moves into sheng-lite=2 (same disabled.plist content as sheng-lite=1 + JOBS).
# v34: hgpu-mhz=502 = OPP 52 (502 MHz) of the 65-OPP table the v33 run read (1400..265 MHz): a sign-off point of gpufreq_mt6897.h
# (16/36/52/64), the highest one below a mid frequency of ~550 MHz; with the v34 kernel the GPU first leaves DVFS_SLEEP (26 MHz sub clock).
# MHZ=1 reads the table only (v33 run).
mhz = os.environ.get('MHZ', '502')
assert re.fullmatch(r'[0-9]{1,4}', mhz), mhz
assert jobs == 'com.apple.WallpaperKit.CollectionsPoster,com.apple.WatchFacesWallpaperSupport.KaleidoscopePoster,com.apple.NanoUniverse.AegirProxyApp.AegirPoster,com.apple.UnityPoster.UnityPosterExtension', jobs
assert u_args.count(' sheng-lite=1 ') == 1 and u_args.count(' sheng-disable-jobs=' + jobs + ' ') == 1 and u_args.endswith(' mali=2'), u_args
m_args = (u_args[:-len(' mali=2')].replace(' sheng-disable-jobs=' + jobs, '', 1).replace(' sheng-lite=1 ', ' sheng-lite=2 ', 1)
          + ' mali=8 mali-metal=1 sheng-gpu-addon=1 mali-sched-wait=2 mali-oom=1 mali-ycbcr-filter=device hgpu-mhz=' + mhz)
assert len(m_args) < 1000 and 'sheng-disable-jobs' not in m_args and 'hakios-gpu-exec' not in m_args and ' hakios-touch=3 ' in m_args, len(m_args)
assert f' hakios-stop-after={stop} ' in m_args and f' hakios-stall={stall} ' in m_args, m_args
m_args = m_args.replace(f' hakios-stall={stall} ', ' hakios-stall=150 ', 1)   # first GPU composition: PanVK/metal2vulkan compiles on 1 CPU may be quiet for >45 s
assert ' hakios-stall=150 ' in m_args, m_args
# v35b: see the header. o's stall (45 s) becomes 150 s in s and si, as in m, so a quiet first SMP boot is not cut short by the stall.
assert m_args.count(' cpus=1 ') == 1 and o_args.count(' cpus=1 ') == 1 and 'sheng-smp' not in m_args + o_args and 'armcpu-' not in o_args, m_args
assert o_args.count(f' hakios-stall={stall} ') == 1, o_args
diag = ' hakios-smp=1 hakios-irqsample=1 hakios-diag-delay=20'   # v35f: the delay
# o's sheng-lite=1 + sheng-disable-jobs=<the four posters> becomes sheng-lite=2 (the same disabled list, v33 BootWatchdogPolicy.c), as in m,
# so s stays below 1000 bytes.
assert o_args.count(' sheng-lite=1 ') == 1 and o_args.count(' sheng-disable-jobs=' + jobs) == 1, o_args
o150 = (o_args.replace(f' hakios-stall={stall} ', ' hakios-stall=150 ', 1).replace(' sheng-disable-jobs=' + jobs, '', 1)
        .replace(' sheng-lite=1 ', ' sheng-lite=2 ', 1))
sg_args = o150.replace(' cpus=1 ', ' cpus=2 ', 1) + ' sheng-smp=1 armcpu-self-ipi=1' + diag.replace('hakios-diag-delay=20', 'hakios-diag-delay=0')   # v35g's s
s_args = sg_args + ' armcpu-spi-ipi=1 armcpu-spi-ipi-base=984'   # v35h
# v36: m2 = m + 2 CPUs with SPI IPIs + hakios-smp=1 only; s4 = s with cpus=4.
assert m_args.count(' cpus=1 ') == 1 and s_args.count(' cpus=2 ') == 1, (m_args, s_args)
m2_args = m_args.replace(' cpus=1 ', ' cpus=2 ', 1) + ' sheng-smp=1 armcpu-self-ipi=1 armcpu-spi-ipi=1 armcpu-spi-ipi-base=984 hakios-smp=1' + ' hfb=385 htdump=40'   # v36b
s4_args = s_args.replace(' cpus=2 ', ' cpus=4 ', 1)
assert len(m2_args) < 1000 and len(s4_args) < 1000 and 'hakios-irqsample' not in m2_args, (len(m2_args), len(s4_args))
# v37: eight cores (E cluster cpu0..3 + P cluster cpu4..7) with the Edge scheduler set up by ArmCpu (armcpu-edge=1).
assert m2_args.count(' cpus=2 ') == 1 and s4_args.count(' cpus=4 ') == 1, (m2_args, s4_args)
m8full_args = m2_args.replace(' cpus=2 ', ' cpus=8 ', 1) + ' armcpu-edge=1'   # v37's m8
m7_args = m8full_args.replace(' cpus=8 ', ' cpus=7 ', 1)   # v38's m8 (as v37m, no prime core); v39: m7
m8_args = m8full_args   # v39: m8 = 8 CPUs (v38f m8full ran 600 s clean)
# v41: m8g = m8 with the SGI IPI path (armcpu-spi-ipi off): ArmCpu v41 C writes ICC_SGI1R_EL1 for real (before, ';' dropped the MSR).
assert m8_args.count(' armcpu-spi-ipi=1 armcpu-spi-ipi-base=984') == 1, m8_args
m8g_args = m8_args.replace(' armcpu-spi-ipi=1 armcpu-spi-ipi-base=984', '', 1)
# v42: the fast copy on top of m8g (SGI IPIs save the 41 bytes of the SPI arguments).
# v44: m8g stops at 300 s; m8t adds htspin=1
assert m8g_args.count(f' hakios-stop-after={stop} ') == 1, m8g_args
m8g_args = m8g_args.replace(f' hakios-stop-after={stop} ', ' hakios-stop-after=300 ', 1)
m8t_args = m8g_args + ' htspin=1'
assert m8g_args.count(' hgpu-mhz=502') == 1, m8g_args
m8g_args = m8g_args.replace(' hgpu-mhz=502', ' hgpu-mhz=' + os.environ.get('MMHZ', '820'), 1)   # v47: OPP 36 (820 MHz)
assert m8g_args.count(' sheng-vsync=60 ') == 1, m8g_args
m8v_args = m8g_args.replace(' sheng-vsync=60 ', ' sheng-vsync=120 ', 1)   # v48
assert len(m8v_args) < 1000, len(m8v_args)
m8g_args = m8g_args + ' sheng-fb-gpu=1'   # v51: option D stage 1 (m8v keeps the v50 args)
m8g_args = m8g_args + ' sheng-fb-flip=1'   # v52: option D stage 2
m8g_args = m8g_args + ' hperf=7 mq=1'   # v53: cpufreq-hw domains 0..2 and DVFSRC to their highest level (one arg: bits 0-2 CPU domains, 3 DRAM; the 1000 B budget)
assert m8g_args.count(' exception_log_max_pid=400') == 1 and m8g_args.count(' hfb=385 ') == 1, m8g_args
m8g_args = m8g_args.replace(' exception_log_max_pid=400', '', 1).replace(' hfb=385 htdump=40', ' hfb=0', 1)   # v59: the freeze repro; v80: no thumbnail, no touch-dump arg (the 1000 B budget)
m8g_args = m8g_args + ' mlogoff=15'
m8g_args = m8g_args.replace(' hakios-hold=15', '', 1) + os.environ.get('V80ARGS', ' hakios-backlight=1 hakios-battery-gauge=1') + os.environ.get('MEXTRA', '')   # v80: the plain m8g plus the backlight (1 = read only, 2 + hakios-bl-level = writes) and the battery gauge   # v67: the paging repro, K-gclk + K-glat; hold 15 is the default (1000 B)
assert len(m8g_args) < 1000, len(m8g_args)
assert len(m8g_args) < 1000, len(m8g_args)
assert m8g_args.count(' mali-sched-wait=2 ') == 1, m8g_args
m8g_args = m8g_args.replace(' mali-sched-wait=2 ', ' mali-sched-wait=1 ', 1)   # v56 (= v55w): the render server's buffers count as scheduled at submit
assert len(m8g_args) < 1000, len(m8g_args)
assert len(m8g_args) < 1000, len(m8g_args)
assert len(m8t_args) < 1000 and 'gopfb' not in m8t_args, len(m8t_args)
s8_args = s4_args.replace(' cpus=4 ', ' cpus=8 ', 1) + ' armcpu-edge=1'
assert len(m8g_args) < 1000 and len(m8_args) < 1000 and len(m7_args) < 1000 and len(s8_args) < 1000 and len(m8full_args) < 1000, (len(m8_args), len(s8_args))
si_args = o150 + ' armcpu-self-ipi=1' + diag
sk_args = o150 + diag   # v35c: no ArmCpu SMP argument at all
s0_args = o150   # v35f: no diagnostic argument
# v35c (reviewer review 2): sj = sk with hakios-idle=0: the idle spins (no WFI; s with cpus=2 never got the WFI idle either, because
# hakios_idle_uniproc needs cpus=1), so the spinning idle is tested apart from cpu1's registration.
assert sk_args.count(' hakios-idle=1 ') == 1, sk_args
sj_args = sk_args.replace(' hakios-idle=1 ', ' hakios-idle=0 ', 1)
sm_args = m_args.replace(' cpus=1 ', ' cpus=2 ', 1) + ' sheng-smp=1 armcpu-self-ipi=1' + diag
for k, v in (('s', s_args), ('si', si_args), ('sm', sm_args), ('sk', sk_args), ('sj', sj_args), ('s0', s0_args), ('sg', sg_args)):
    assert len(v) < 1000 and f' hakios-stop-after={stop} ' in v and ' hakios-stall=150 ' in v, (k, len(v))
assert 'mali=' not in s_args and 'hakios-touch' not in s_args and 'hgpu' not in s_args, s_args
t_args = o_args.replace(f' hakios-stop-after={stop} ', ' hakios-stop-after=300 ', 1) + ' hakios-touch=1'
assert ' hakios-stop-after=300 ' in t_args and len(t_args) < 1000, len(t_args)
assert len(i_args) < 1000, len(i_args)
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
back = int(stop) + int(hold)
new = (entry('m8g', 'HakiOS v68 (home-paging repro htsyn=150 htpg=20, K-gclk + K-glat, wake-up latency log, GPU thermal fallback): GPU compositing + GPU blit with buffer flip, render and blit in one CSF group (mq=1), mali-sched-wait=1, persistent host-buffer pins (no deadlock), CPUs at ~75 % OPP with the 85 C guard (hperf=7), GPU 820 MHz, quiet log, freeze diagnostics on, 300 s (back after ~315 s)', m8g_args)
       + entry('m8v', 'HakiOS v48 = m8g with sheng-vsync=120 (refresh published and vsync ticks at 120 Hz) (back after ~315 s)', m8v_args)
       + entry('m8', f'HakiOS v41 GPU COMPOSITING ON 8 CPUs, SPI IPIs (ArmCpu asm fixes A-D, K-xc idle snapshot): m2 with cpus=8 armcpu-edge=1 (back after ~{back} s)', m8_args)
       + entry('m7', f'HakiOS v39 GPU COMPOSITING ON 7 CPUs (4 A510 + 3 A715, no prime core; = v38 m8): m2 with cpus=7 armcpu-edge=1 (back after ~{back} s)', m7_args)
       + entry('m8full', f'HakiOS v39 GPU COMPOSITING ON 8 CPUs (= m8, kept for v38 run names) (back after ~{back} s)', m8full_args)
       + entry('s8', f'HakiOS v39 SMP 8 CPUs, SPI IPIs, no GPU: s4 with cpus=8 armcpu-edge=1 (stall 150; back after ~{back} s)', s8_args)
       + entry('m2', f'HakiOS v36b GPU COMPOSITING ON 2 CPUs: m + cpus=2 SPI IPIs hakios-smp=1, fewer thumbnails (hfb=385) and touch dumps (htdump=40) (back after ~{back} s)', m2_args)
       + entry('s', f'HakiOS v35i SMP 2 CPUs, SPI IPIs: o + cpus=2 sheng-smp=1 armcpu-self-ipi=1 armcpu-spi-ipi=1 armcpu-spi-ipi-base=984 + diagnostics (stall 150; back after ~{back} s)', s_args)
       + entry('s4', f'HakiOS v36 SMP 4 CPUs, SPI IPIs: s with cpus=4 (stall 150; back after ~{back} s)', s4_args)
       + entry('sg', f'HakiOS v35i SMP 2 CPUs, SGI IPIs (= v35g s) + IPI diagnostics (stall 150; back after ~{back} s)', sg_args)
       + entry('sk', f'HakiOS v35i KERNEL+DIAG ONLY, DIAG FROM 20 s: o + hakios-smp=1 hakios-irqsample=1 hakios-diag-delay=20, cpus=1 (stall 150; back after ~{back} s)', sk_args)
       + entry('s0', f'HakiOS v35i BASELINE: o (stall 150, sheng-lite=2), cpus=1, no diagnostic argument (back after ~{back} s)', s0_args)
       + entry('si', f'HakiOS v35i SELF-SGI ONLY: o + cpus=1 armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1 (stall 150; back after ~{back} s)', si_args)
       + entry('sj', f'HakiOS v35i KERNEL+DIAG, SPINNING IDLE: sk with hakios-idle=0 (stall 150; back after ~{back} s)', sj_args)
       + entry('sm', f'HakiOS v35i SMP 2 CPUs WITH GPU (= v35 s) + hakios-irqsample=1 (back after ~{back} s)', sm_args)
       + entry('m', f'HakiOS v34 GPU COMPOSITING: u + backboardd/SpringBoard on the Metal plug-in (mali=8, mali-metal=1, sheng-gpu-addon=1, mali-sched-wait=2, GPU active + hgpu-mhz={mhz}; touch, swipe, fb thumbnails; back after ~{back} s)', m_args)
       + entry('g', f'HakiOS v32 GPU+METAL TEST: gpu-test + PanVK + Metal plug-in self-test (v11 env) as init (mali=7, mali-metal=1, sheng-gpu-addon=1, mali-diag=1, mali-oom=1, hakios-gpu-exec=1; no launchd; back after ~{back} s)', g_args)
       + entry('u','HakiOS v26: touch + Mali (mali=2: CSF firmware + MCU) (hgpu=1: GPUEB IPI, GPU_ID) + synthetic swipe + fb thumbnails (back after ~615 s)', u_args)
       + entry('t', 'HakiOS v23t touch stage 0+1 (read-only SPI2/NT36532 diagnostics; posters off; back after ~315 s)', t_args)
       + entry('o', f'HakiOS v22 (posters off, fixed battery; back after ~{back} s)'
             + (f' [ufs={ufs} {extra}]' if (extra or ufs != "7") else ''), o_args)
       + entry('p', f'HakiOS v22 with the wallpaper posters on (as v21; back after ~{back} s)', p_args)
       + entry('i2', f'HakiOS v22 RESET DATA (sheng-data-reset=1: re-initialise the Data store from the seed; then use o; back after ~{back} s)', i_args)
       + entry('r', 'HakiOS v17 diagnostics on v18 (hakios-ufs=6: window logs, then the root is refused -> panic -> Android)', run(120) + ' hakios-ufs=6')
       + entry('w', 'HakiOS v12 idle run on v18 (no storage driver: ends with the root-wait panic -> Android)', run(120)))
t = t[:m.start()] + new + t[m.end():]
dflt = os.environ.get('DEFAULT', 'm8g'); assert dflt in ('m8v', 's8', 'm8', 'm8g', 'm7', 'm8full', 'm2', 's4', 's', 'sg', 'si', 'sm', 'sk', 'sj', 's0', 'm', 'g', 'u', 't', 'o', 'p', 'i2', 'r', 'w'), dflt
t = t.replace('default = "xnu"', f'default = "{dflt}"')
assert f'default = "{dflt}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
