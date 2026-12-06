set -euo pipefail
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
cp -n $W/make-hakios-ramoops-console.py $W/make-hakios-ramoops-console.v11w.py.bak
cp -n $W/xnu/hakios-ramoops-console.patch $W/hakios-ramoops-console.v11w.patch.bak
cp $W/make-hakios-ramoops-console.v11w.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen13.py
cd /root/stage2/xnu-hakios
git checkout -q -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff > $W/xnu/hakios-ramoops-console.patch
git diff --stat | tail -2
grep -c "HAKIOS-UFS-PROBE" pexpert/arm/pe_init.c
cp $W/xnu/hakios-ramoops-console.patch /root/stage2/device-tb375fc-17/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen13.py /root/stage2/device-tb375fc-17/patches/
echo synced
