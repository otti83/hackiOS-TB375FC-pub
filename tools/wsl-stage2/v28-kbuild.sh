# v28 kernel: v27 + the PanVK ICD (libvulkan_panfrost.dylib) as the third gpu_files.inc file (scripts/build-gpu-test.sh ICD=panvk, clang-20)
# + hakios-gpu-exec.c.inc v28 (inflate in 1 MiB pieces; init_override closes the mmap grant on the fallback).
# -j 2: the GPU pipeline shares this WSL.
L=/root/stage2/logs/139-kernel-v28.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
test -f /root/stage2/gpu-test-out/gpu_files.inc || { echo "no gpu_files.inc: run scripts/build-gpu-test.sh first"; echo "build kernel rc=99"; exit 1; }
grep -q '"libvulkan_panfrost.dylib"' /root/stage2/gpu-test-out/gpu_files.inc || { echo "gpu_files.inc has no PanVK ICD: run ICD=panvk scripts/build-gpu-test.sh"; echo "build kernel rc=98"; exit 1; }
sha256sum /root/stage2/gpu-test-out/gpu_files.inc
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
./unixnu build kernel -D $D -j 2
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
ls -l $O/kernel/kernel.macho
echo "end $(date -u +%FT%TZ)"
