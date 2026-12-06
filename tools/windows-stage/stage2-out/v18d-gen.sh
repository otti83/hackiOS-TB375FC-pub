set -euo pipefail
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
cd $W && sed -i 's/\r$//' gen18d.py
[ -f $W/make-hakios-ramoops-console.v14s.py.bak ] || cp $W/make-hakios-ramoops-console.py $W/make-hakios-ramoops-console.v14s.py.bak
cp $W/make-hakios-ramoops-console.v14s.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen18d.py
cd /root/stage2/xnu-hakios
git status --short | head -3
git branch --show-current
git switch -q -c hakios/v18d-ring 2>/dev/null || git switch -q hakios/v18d-ring
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c "hakios_prz_flush_repeats\|hk_keep_lo" pexpert/arm/pe_init.c
cp $W/xnu/hakios-ramoops-console.patch /root/stage2/device-tb375fc-17/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen18d.py /root/stage2/device-tb375fc-17/patches/
echo synced
