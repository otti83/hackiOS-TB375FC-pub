set -euo pipefail
# v35 (UniXNU-Build): the kernel patch = v21's hakios-ramoops-console.patch + gen35.py (SMP-safe ring, per-core idle, K-smp lines).
# The Windows mirror's make script is the v21 one (identical to the WSL repo's, checked 2026-12-02); it is kept as .v21.py.bak.
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
R=/root/stage2/device-tb375fc-17
cd $W && sed -i 's/\r$//' gen35.py
[ -f $W/make-hakios-ramoops-console.v21.py.bak ] || cp $W/make-hakios-ramoops-console.py $W/make-hakios-ramoops-console.v21.py.bak
# (first run only: the backup was compared with the WSL repo's v21 make script; the repo now holds the v35 one)
MSYS=; git -C $R show 7ede811:patches/make-hakios-ramoops-console.py | cmp - $W/make-hakios-ramoops-console.v21.py.bak
cp $W/make-hakios-ramoops-console.v21.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen35.py
cd /root/stage2/xnu-hakios
git switch -q hakios/v21-memory
git switch -q -c hakios/v35-smp 2>/dev/null || git switch -q hakios/v35-smp
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c "hk_out_enter\|hk_smp_report\|hakios_prz_write" pexpert/arm/pe_init.c osfmk/console/serial_console.c
git add -A && git commit -q -m "v35 kernel tree: SMP-safe ring writer, per-core idle accounting, K-smp lines (gen35.py)"; git log -1 --oneline
cp $W/xnu/hakios-ramoops-console.patch $R/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen35.py $R/patches/
cd $R && git status --short
echo generated
