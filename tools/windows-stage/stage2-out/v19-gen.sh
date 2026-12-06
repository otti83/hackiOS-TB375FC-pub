set -euo pipefail
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
cd $W && sed -i 's/\r$//' gen19.py
[ -f $W/make-hakios-ramoops-console.v18d.py.bak ] || cp $W/make-hakios-ramoops-console.py $W/make-hakios-ramoops-console.v18d.py.bak
cp $W/make-hakios-ramoops-console.v18d.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen19.py
cd /root/stage2/xnu-hakios
git switch -q -c hakios/v19-display 2>/dev/null || git switch -q hakios/v19-display
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c "hakios_bp_user_fault2\|hakios_screen_yield\|sheng_boot_watchdog_policy" pexpert/arm/pe_init.c osfmk/kern/boot_progress.h bsd/kern/kern_exec.c
cp $W/xnu/hakios-ramoops-console.patch /root/stage2/device-tb375fc-17/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen19.py /root/stage2/device-tb375fc-17/patches/
echo synced
