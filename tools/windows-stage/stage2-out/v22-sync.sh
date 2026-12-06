set -euo pipefail
# v22: payload/kernel only (FD = v21). Sync the changed board files from the Windows mirror to the WSL repo; the kernel patch is v21's.
M=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
R=/root/stage2/device-tb375fc-17
for f in package/Tb375fcBattery.cpp package/LegacyDisplayProbe.cpp scripts/build-tb375fc-legacy-display.py scripts/v22-menu.sh; do
  tr -d '\r' < $M/$f > $R/$f
done
cd /root/stage2/xnu-hakios && git switch -q hakios/v21-memory && git status --short | head -3
cd $R && git status --short
