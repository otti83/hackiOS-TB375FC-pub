# v31 kernel: v30 + hakios-gpu-exec v31 (patches/tools/hakios-gpu-exec.c.inc: the mmap grant also covers the GPU addon's
# NativeMaliMetal.bundle when UniXNU's addon mount reached stage 3; addon counters printed with sheng-gpu-addon=1) + gpu-test files of
# scripts/build-gpu-test.sh with PLUGIN_EXE (plug-in cdhash in the owner module) and ICD_IN_KERNEL=0 (the ICD travels in the GPU addon).
# Mali.cpp (Ken-u/Mali 7167b67 + HakiOS patches 1+2 v30) unchanged: mali-metal=1 (publishAccelerator) is already in it.
L=/root/stage2/logs/143-kernel-v31.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
G=/root/stage2/gpu-test-out
test -f $G/gpu_files.inc || { echo "no gpu_files.inc: run scripts/build-gpu-test.sh first"; echo "build kernel rc=99"; exit 1; }
grep -q 'ICD_IN_KERNEL=0, PLUGIN_EXE=/' $G/manifest.txt || { echo "gpu-test-out is not a v31 build (ICD_IN_KERNEL=0 PLUGIN_EXE=...)"; echo "build kernel rc=98"; exit 1; }
! grep -q '"libvulkan_panfrost.dylib"' $G/gpu_files.inc || { echo "gpu_files.inc still carries the ICD"; echo "build kernel rc=97"; exit 1; }
grep -q 'addon: mmap granted' $D/patches/xnu/hakios-gpu-exec.patch || { echo "hakios-gpu-exec.patch is not the v31 one"; echo "build kernel rc=96"; exit 1; }
sha256sum $G/gpu_files.inc $D/patches/xnu/hakios-gpu-exec.patch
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
