# v33 kernel: v31 kernel sources + (1) hakios-gpu-exec v33 (patches/tools/hakios-gpu-exec.c.inc: the render server's framebuffer preferences of
# UniXNU-evb10 evb10_gpu_prefs_write, when launchd is init with sheng-gpu-addon=1 mali-metal=1), (2) package/Mt6897GpuPower.cpp hgpu-mhz (GPUEB
# CMD_COMMIT), (3) package/BootWatchdogPolicy.c sheng-lite=2 (lite list + the four posters), (4) package/LegacyDisplayProbe.cpp hakios_copy_gpu
# counters and package/Tb375fcTouchDiag.cpp "K-disp:" lines with the thumbnails. gpu_files.inc unchanged (the v31/v32 one).
L=/root/stage2/logs/145-kernel-v33.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
G=/root/stage2/gpu-test-out
test -f $G/gpu_files.inc || { echo "no gpu_files.inc"; echo "build kernel rc=99"; exit 1; }
echo "2dfc9007  gpu_files.inc prefix expected"; sha256sum $G/gpu_files.inc | grep -q '^2dfc9007' || { echo "gpu_files.inc is not the v31/v32 one"; echo "build kernel rc=98"; exit 1; }
grep -q 'hakios_gpu_prefs_write' $D/patches/xnu/hakios-gpu-exec.patch || { echo "hakios-gpu-exec.patch is not the v33 one"; echo "build kernel rc=96"; exit 1; }
grep -q 'hgpu-mhz' $D/package/Mt6897GpuPower.cpp && grep -q 'lite_posters' $D/package/BootWatchdogPolicy.c && grep -q 'hakios_copy_gpu' $D/package/LegacyDisplayProbe.cpp \
  && grep -q 'K-disp' $D/package/Tb375fcTouchDiag.cpp || { echo "package files are not the v33 ones"; echo "build kernel rc=95"; exit 1; }
sha256sum $G/gpu_files.inc $D/patches/xnu/hakios-gpu-exec.patch $D/package/Mt6897GpuPower.cpp $D/package/BootWatchdogPolicy.c $D/package/LegacyDisplayProbe.cpp $D/package/Tb375fcTouchDiag.cpp
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
./unixnu build kernel -D $D -j 4
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
ls -l $O/kernel/kernel.macho
echo "end $(date -u +%FT%TZ)"
