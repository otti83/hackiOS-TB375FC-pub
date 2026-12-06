# v27 kernel: v26 + hakios-gpu-exec.patch (gpu-test as init with hakios-gpu-exec=1) + hakios-sctlr-uct.patch + gpu_files.inc in Mali.
# -j 2: a long LLVM build and the GPU pipeline share this WSL.
L=/root/stage2/logs/138-kernel-v27.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
test -f /root/stage2/gpu-test-out/gpu_files.inc || { echo "no gpu_files.inc: run scripts/build-gpu-test.sh first"; echo "build kernel rc=99"; exit 1; }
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
echo "end $(date -u +%FT%TZ)"
