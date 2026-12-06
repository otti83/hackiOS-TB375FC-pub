set -euo pipefail
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
cd $W && sed -i 's/\r$//' gen19.py gen20.py gen21.py
cp $W/make-hakios-ramoops-console.v18d.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen19.py
python3 $W/gen20.py
python3 $W/gen21.py
cd /root/stage2/xnu-hakios
git switch -q hakios/v20-memory
git switch -q -c hakios/v21-memory 2>/dev/null || git switch -q hakios/v21-memory
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c "mem: span phys=|4 KiB pages; unlocked\|vm_page_free_count, vm_page_active_count\|exec process signature accepted" pexpert/arm/pe_init.c
R=/root/stage2/device-tb375fc-17
M=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
cp $W/xnu/hakios-ramoops-console.patch $R/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen20.py $W/gen21.py $R/patches/
tr -d '\r' < $M/board.toml > $R/board.toml
tr -d '\r' < $M/package/Mt6897Ufs/Mt6897UfsBlock.cpp > $R/package/Mt6897Ufs/Mt6897UfsBlock.cpp
tr -d '\r' < $M/scripts/v21-menu.sh > $R/scripts/v21-menu.sh
cd $R && git status --short
echo synced
