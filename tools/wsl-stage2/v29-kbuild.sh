# v29 kernel: v28 + HakiOS Mali patch 2 (package/Mali/patch_mali_mt6897.py: coherency/L2 register logs, gMemAttr/gLeafForce, "hakios-diag"
# lines through MALI_LOG when mali-diag=1) + gpu-test with the v29 compute diagnostics (scripts/patch_vk_test_v29.py; new owner bundle 3019152c).
# -j 2: the GPU pipeline shares this WSL.
L=/root/stage2/logs/140-kernel-v29.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
test -f /root/stage2/gpu-test-out/gpu_files.inc || { echo "no gpu_files.inc: run scripts/build-gpu-test.sh first"; echo "build kernel rc=99"; exit 1; }
grep -q '"libvulkan_panfrost.dylib"' /root/stage2/gpu-test-out/gpu_files.inc || { echo "gpu_files.inc has no PanVK ICD: run ICD=panvk scripts/build-gpu-test.sh"; echo "build kernel rc=98"; exit 1; }
grep -q 'patch_vk_test_v29' $D/scripts/build-gpu-test.sh || { echo "build-gpu-test.sh without the v29 diagnostics"; echo "build kernel rc=97"; exit 1; }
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
