set -euo pipefail
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
cp $W/make-hakios-ramoops-console.v13.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen14.py
cp $W/make-hakios-ramoops-console.py $W/make-hakios-ramoops-console.v14.py.bak
python3 $W/gen14s.py
cd /root/stage2/xnu-hakios
git status --short | head -3
git switch -q hakios/v14-ufs-init
git switch -q -c hakios/v14s-ufs-s1
# fresh baseline content (23c1919 = fully patched baseline), then apply the generator
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c "HAKIOS-UFS-S1 BEGIN" pexpert/arm/pe_init.c
echo "== vs v14 (84e0b00):"; git diff --stat 84e0b00 | tail -3
cp $W/xnu/hakios-ramoops-console.patch /root/stage2/device-tb375fc-17/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen14.py $W/gen14s.py /root/stage2/device-tb375fc-17/patches/
echo synced
