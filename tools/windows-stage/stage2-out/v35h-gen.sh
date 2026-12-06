set -euo pipefail
# v35h (UniXNU-Build): the kernel patch = v21 + gen35 + 35b + 35c + 35f + 35g + 35h (IPI diagnostics). ArmCpu: the board copy (drivers/ArmCpu).
# The Windows mirror's make script is the v21 one (identical to the WSL repo's, checked 2026-12-02); it is kept as .v21.py.bak.
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
R=/root/stage2/device-tb375fc-17
cd $W && sed -i 's/\r$//' gen35.py gen35b.py gen35c.py gen35f.py gen35g.py gen35h.py
[ -f $W/make-hakios-ramoops-console.v21.py.bak ] || cp $W/make-hakios-ramoops-console.py $W/make-hakios-ramoops-console.v21.py.bak
# (first run only: the backup was compared with the WSL repo's v21 make script; the repo now holds the v35 one)
MSYS=; git -C $R show 7ede811:patches/make-hakios-ramoops-console.py | cmp - $W/make-hakios-ramoops-console.v21.py.bak
cp $W/make-hakios-ramoops-console.v21.py.bak $W/make-hakios-ramoops-console.py
python3 $W/gen35.py
python3 $W/gen35b.py
python3 $W/gen35c.py
python3 $W/gen35f.py
python3 $W/gen35g.py
python3 $W/gen35h.py
cd /root/stage2/xnu-hakios
git switch -q hakios/v35g-smp
git switch -q -c hakios/v35h-smp 2>/dev/null || git switch -q hakios/v35h-smp
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c 'hk_sgi_probe' pexpert/arm/pe_init.c
git add -A && git commit -q -m "v35h kernel tree: v35g + IPI diagnostics (gen35h.py)"; git log -1 --oneline
cp $W/xnu/hakios-ramoops-console.patch $R/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen35.py $W/gen35b.py $W/gen35c.py $W/gen35f.py $W/gen35g.py $W/gen35h.py $R/patches/
cd $R && git status --short
echo generated
