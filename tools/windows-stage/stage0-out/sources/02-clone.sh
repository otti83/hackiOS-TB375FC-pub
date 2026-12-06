#!/bin/bash
# Stage 0: clone the allowed public repositories (no submodule init yet; inspect first).
set -euo pipefail
W=/root/stage0/src
mkdir -p "$W" /root/stage0/logs
cd "$W"
{
[ -d Mu-Silicium ] || git clone https://github.com/Project-Silicium/Mu-Silicium.git Mu-Silicium
git -C Mu-Silicium checkout --detach 964a886f
git -C Mu-Silicium log -1 --format='%H %cd %s'
[ -d UniXNU ] || git clone https://github.com/UniXNU/UniXNU.git UniXNU
git -C UniXNU checkout --detach 5dc00d201496a1e7a72d1f5db23f041eb94ace1c
git -C UniXNU log -1 --format='%H %cd %s'
echo '--- Mu-Silicium .gitmodules'; cat Mu-Silicium/.gitmodules
echo '--- Mu-Silicium submodule pins'; git -C Mu-Silicium submodule status || true
echo '--- UniXNU DarwinBoot pin'; git -C UniXNU ls-tree HEAD drivers/DarwinBoot
} 2>&1 | tee /root/stage0/logs/02-clone.log
