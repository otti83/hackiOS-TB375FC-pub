#!/bin/bash
# Stage 0: OemPkg (MsAltBootLib etc.) lives in Mu-Silicium's Common/Mu_OEM_Sample submodule.
set -euo pipefail
{
cd /root/stage0/src/Mu-Silicium
git submodule update --init Common/Mu_OEM_Sample
git -C Common/Mu_OEM_Sample log -1 --format='%H %cd %s'
rm -rf /root/stage0/work/Mu-Silicium/Common/Mu_OEM_Sample
cp -a Common/Mu_OEM_Sample /root/stage0/work/Mu-Silicium/Common/
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gdb-multiarch >/dev/null && gdb-multiarch --version | head -1
} 2>&1 | tee /root/stage0/logs/09-oem.log
sed -i 's#:\$M/Common/Mu:#:$M/Common/Mu:$M/Common/Mu_OEM_Sample:#' /mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0/08-build.sh
grep -n 'PACKAGES_PATH=' /mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0/08-build.sh
