# v56 kernel: v55r + K-mem (DVFSRC), GPU job trace, mfs fence poll, hperf bit 3 (DVFSRC INIT).
# v55r kernel: v55q + the devinfo taken from the LK device tree (atag,devinfo only).
# v55q kernel: v55 + the efuse window shift (0x2c) found at run time.
# v55 kernel: v54b + K-temp (LVTS MCU temperature, read only) and the 85 C guard; prime domain only with a validated guard.
# v54b kernel: v54 after the reviewer v54 review (atomic gate, restore confirmed by read-back).
# v54 kernel: v53c + prime domain behind hperf bit 2, request/restore lock and gate, ring markers (no thermal guard).
# v53c kernel: v53b after the reviewer v53b review (independent restore thread, domains 0 and 1 only, 75 % request, no DVFSRC).
# v53b kernel: v53 after the reviewer review (no ENABLE write, hperf=3, boot PERF_STATE restored before the STOP).
# v53 kernel: v52 + K-perf (CPU/DRAM frequency measurement, optional highest-OPP requests: hperf).
# v52 kernel: v51 + option D stage 2 (double buffer + OVL flip, K-flip timing lines).
# v51 kernel: v50 + GPU hand-off presenter attached with sheng-fb-gpu=1; K-m4u OVL only.
# v50 kernel: v49 + read-only K-m4u diagnostics (m4u-plan.md stage 1).
# v49 kernel: v48 + read-only scanout diagnostics (K-scan: surface contiguity, OVL0/OVL1 registers).
# v48 kernel: v47 + refresh published at 60 Hz.
# v47 kernel: v46 + source flush timing / attribute (K-fc2).
# v46 kernel: v45 + single-thread fast copy with the handover attribute re-check, OPP sign-off line.
# v45 kernel: v44 + package v45 (touch htwait).
# v44 kernel: v43 + gen44.py (timer-expire counters only) + package v44 (K-tmr counters, htspin).
# v43 kernel (kernel tree gen43.py on v41; board copies: ArmCpu make-armcpu-v42.py, GopFramebuffer make-gopfb-v43.py, package v43-display-probe.py) on the v42 kernel (board copies on v41: ArmCpu make-armcpu-v42.py timer-interrupt diagnostics; GopFramebuffer make-gopfb-v42.py gopfb-fastcopy + atomic stale counter; package v42-display-probe.py K-fc/K-tmr lines; kernel tree unchanged: xnu-hakios a1050ce) on the v41 kernel (ArmCpu v41 A-D: counter, lock DAIF, SGI write, barriers; gen41 K-xc idle snapshot; display v41) on the v40 kernel (gen40.py K-xc fix; GopFramebuffer board copy make-gopfb-v40.py; v40-display-probe.py) on the v39 kernel (gen39.py: CNTVCT timing, K-xc, ring wait 10 ms; gen38 not applied; package K-disp2 frame-pacing lines) on the v37 (gen38.py: K-tb lines, ring wait 10 ms) on the v37 (patches/xnu/native-smp-type-clusters.patch: MAX_CPU_CLUSTERS 2, __ARM_AMP__, Edge defaults) on the v36b (gen36b.py; package/Tb375fcTouchDiag.cpp htdump/hfb mask) on the v36 (gen36.py; board ArmCpu v36: serialized IPI SPI configuration) on the v35i (gen35i.py; board ArmCpu v35h+v35i: SGI 1..15 counted, not panicked) on the v35h (gen35h.py IPI diagnostics; ArmCpu = the board copy drivers/ArmCpu, make-armcpu-v35h.py) on the v35g (gen35g.py: the stall check without unsigned wrap) on the v35f (gen35f.py: hakios-diag-delay, K-smp ring only) on the v35c (gen35c.py: K-irqx at the end of each IRQ, sleh.c hook) on the v35b (gen35b.py: IRQ-entry K-irq sampler, K-gic at the ADT address) on the v34 kernel sources (package/ unchanged, gpu_files.inc 2dfc9007) + patches/xnu/hakios-ramoops-console.patch from gen35.py
# (SMP-safe ramoops ring writer, per-core WFI accounting, no second exit from the pulse, hakios-smp=1 K-smp lines; notes/cpu/v35-build.md).
L=/root/stage2/logs/179-kernel-v56.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
G=/root/stage2/gpu-test-out
test -f $G/gpu_files.inc || { echo "no gpu_files.inc"; echo "build kernel rc=99"; exit 1; }
sha256sum $G/gpu_files.inc | grep -q '^2dfc9007' || { echo "gpu_files.inc is not the v31..v33 one"; echo "build kernel rc=98"; exit 1; }
grep -q 'hakios_gpu_prefs_write' $D/patches/xnu/hakios-gpu-exec.patch || { echo "hakios-gpu-exec.patch is not the v33 one"; echo "build kernel rc=96"; exit 1; }
grep -q 'CMD_ACTIVE_SLEEP_CONTROL' $D/package/Mt6897GpuPower.cpp && grep -q 'lite_posters' $D/package/BootWatchdogPolicy.c && grep -q 'hakios_copy_gpu' $D/package/LegacyDisplayProbe.cpp \
  && grep -q 'K-disp' $D/package/Tb375fcTouchDiag.cpp && grep -q 'htdump' $D/package/Tb375fcTouchDiag.cpp || { echo "package files are not the v34 ones"; echo "build kernel rc=95"; exit 1; }
grep -q 'hk_xc_report' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hakios_disp_pacing_line' $D/package/Tb375fcTouchDiag.cpp && grep -q 'hkGapTick' $D/package/LegacyDisplayProbe.cpp && grep -q 'native_legacy_disp_validated' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'hk_xc_ref_mask' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'native_legacy_swap_end' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'hkDtrOrder' $D/package/LegacyDisplayProbe.cpp && grep -q 'hk_vct_read' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hk_xc_lag_jump' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hk_xc_snapshot' $D/patches/xnu/hakios-ramoops-console.patch && grep -q '__builtin_arm_rsr64 ("CNTVCT_EL0")' $D/drivers/ArmCpu/ArmCpu.cpp && ! grep -q '__asm__ volatile ("[^"]*;' $D/drivers/ArmCpu/ArmCpu.cpp && grep -q 'waits\[5\]' $D/package/LegacyDisplayProbe.cpp && grep -q '!request || sequence!=hkGpuSeq' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'hkGenLock' $D/package/LegacyDisplayProbe.cpp && test -f $D/drivers/GopFramebuffer/NativeGOPHandoff.h && ! grep -q '__asm__ volatile ("[^"]*;' /root/stage2/xnu-hakios/pexpert/arm/pe_init.c && grep -q '^native-smp-type-clusters.patch' $D/patches/xnu/series && grep -q 'dump_total_lines' $D/package/Tb375fcTouchDiag.cpp && grep -q 'every 60 pulses' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hk_fb_owner' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hakios_texp_count' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hkScanoutVA' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && ! grep -q 'hakios_texp_lr' $D/package/LegacyDisplayProbe.cpp && ! grep -q 'kstackptr' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'htwaitTicks' $D/package/Tb375fcTouchDiag.cpp && grep -q 'scanoutBootVA' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'hakios_fcx' $D/package/LegacyDisplayProbe.cpp && grep -q 'hz>=60 && hz<=240)native_legacy_set_refresh_properties' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'armcpu_tmr_masked' $D/drivers/ArmCpu/ArmCpu.cpp && grep -q 'fcTakeOver' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'hakios_scanout_wc_va' $D/package/Tb375fcTouchDiag.cpp && grep -q 'hakios_fastcopy' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q '__atomic_fetch_add(&hakios_gpu_stale_completions' $D/drivers/GopFramebuffer/NativeLegacyDisplay.cpp && grep -q 'K-tmr: shot' $D/package/LegacyDisplayProbe.cpp && grep -q 'gSpiIpiCfgLock' $D/drivers/ArmCpu/ArmCpu.cpp && grep -q 'gen36.py' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'armcpu_sgi_other' $D/drivers/ArmCpu/ArmCpu.cpp && grep -q 'hk_sgi_probe_t' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'armcpu-spi-ipi-base' $D/drivers/ArmCpu/ArmCpu.cpp && grep -q 'hk_sgi_probe' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'last < now' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hk_diag_started' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hakios_bp_irq_exit' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hk_irq_sample' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hk_smp_report' $D/patches/xnu/hakios-ramoops-console.patch && grep -q 'hakios_prz_write(str, size)' $D/patches/xnu/hakios-ramoops-console.patch || { echo 'sources are not the v42 ones'; echo 'build kernel rc=94'; exit 1; }
sha256sum $D/patches/xnu/hakios-ramoops-console.patch $G/gpu_files.inc $D/patches/xnu/hakios-gpu-exec.patch $D/package/Mt6897GpuPower.cpp $D/package/BootWatchdogPolicy.c $D/package/LegacyDisplayProbe.cpp $D/package/Tb375fcTouchDiag.cpp
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
./unixnu build kernel -D $D -j 4 --local-module driver:ArmCpu=$D/drivers/ArmCpu --local-module driver:GopFramebuffer=$D/drivers/GopFramebuffer
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
ls -l $O/kernel/kernel.macho
echo "end $(date -u +%FT%TZ)"
