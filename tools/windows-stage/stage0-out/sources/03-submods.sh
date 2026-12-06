#!/bin/bash
# Stage 0: fetch only the submodules the TB375FC platform needs.
set -euo pipefail
W=/root/stage0/src
cd "$W/Mu-Silicium"
{
git submodule update --init Mu_Basecore
git -C Mu_Basecore log -1 --format='%H %cd %s'
git submodule update --init Common/Mu
# liimagination used mu_plus b39b6499 (task_plan.md:120, findings.md:381), not the gitlink d491bf02.
git -C Common/Mu fetch origin b39b6499 2>/dev/null || git -C Common/Mu fetch origin
git -C Common/Mu checkout --detach b39b6499
git -C Common/Mu log -1 --format='%H %cd %s'
echo '--- mu_basecore .gitmodules'; cat Mu_Basecore/.gitmodules
echo '--- mu_basecore submodule pins'; git -C Mu_Basecore submodule status
echo '--- mu_plus .gitmodules'; cat Common/Mu/.gitmodules 2>/dev/null || echo none
echo '--- DarwinBoot submodule'
git -C "$W/UniXNU" submodule update --init drivers/DarwinBoot
git -C "$W/UniXNU/drivers/DarwinBoot" log -1 --format='%H %cd %s'
} 2>&1 | tee /root/stage0/logs/03-submods.log
