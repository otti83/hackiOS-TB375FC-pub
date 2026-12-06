# v30 kernel: v29 + HakiOS Mali patch 2 v30 items 9-12 (package/Mali/patch_mali_mt6897.py: Panthor non-coherent memattr by default, "hakios-diag memattr=same|boot" guards, "hakios-diag cs", mali-oom=1 tiler OOM answers)
# + gpu-test with scripts/patch_vk_test_v30.py (compute diagnostics, v29 review folded in; vk_gfx "cs" dump on a fence timeout; new owner bundle c1969788).
# -j 2: the GPU pipeline shares this WSL.
L=/root/stage2/logs/141-kernel-v30.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
test -f /root/stage2/gpu-test-out/gpu_files.inc || { echo "no gpu_files.inc: run scripts/build-gpu-test.sh first"; echo "build kernel rc=99"; exit 1; }
grep -q '"libvulkan_panfrost.dylib"' /root/stage2/gpu-test-out/gpu_files.inc || { echo "gpu_files.inc has no PanVK ICD: run ICD=panvk scripts/build-gpu-test.sh"; echo "build kernel rc=98"; exit 1; }
grep -q 'patch_vk_test_v30' $D/scripts/build-gpu-test.sh || { echo "build-gpu-test.sh without the v29 diagnostics"; echo "build kernel rc=97"; exit 1; }
sha256sum /root/stage2/gpu-test-out/gpu_files.inc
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
