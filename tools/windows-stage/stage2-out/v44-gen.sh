# v44: v43-gen.sh + gen44.py (reviewer v43 safety: no stack reads in thread_timer_expire).
set -euo pipefail
# v43 (UniXNU-Build): the kernel patch = v36b + gen39 + gen40 + gen41 + gen43 (screen ownership under hk_lock, no re-attach, requested STOP, timer-ended waits sampled in thread_timer_expire; notes/cpu/v43-build.md). v42 did not change the kernel tree (no gen42).
# Was: v41: the kernel patch = v36b + gen39 + gen40 + gen41 (K-xc idle-side snapshot under a per-core sequence lock; notes/cpu/v41-build.md).
# The Windows mirror's make script is the v21 one (identical to the WSL repo's, checked 2026-12-02); it is kept as .v21.py.bak.
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
R=/root/stage2/device-tb375fc-17
cd $W && sed -i 's/\r$//' gen35.py gen35b.py gen35c.py gen35f.py gen35g.py gen35h.py gen35i.py gen36.py gen36b.py gen39.py gen40.py gen41.py gen43.py gen44.py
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
python3 $W/gen35i.py
python3 $W/gen36.py
python3 $W/gen36b.py
python3 $W/gen39.py
python3 $W/gen40.py
python3 $W/gen41.py
python3 $W/gen43.py
python3 $W/gen44.py
cd /root/stage2/xnu-hakios
git switch -q hakios/v43-smp
git switch -q -c hakios/v44-smp 2>/dev/null || git switch -q hakios/v44-smp
git checkout -q 23c1919 -- .
python3 $W/make-hakios-ramoops-console.py /root/stage2/xnu-hakios
git diff 23c1919 > $W/xnu/hakios-ramoops-console.patch
git diff 23c1919 --stat | tail -1
grep -c 'hk_fb_owner' pexpert/arm/pe_init.c; grep -c 'hakios_texp_count' osfmk/kern/sched_prim.c
git add -A && git commit -q -m "v44 kernel tree: v43 with the timer-expire sampler reduced to per-core counters (gen44.py)"; git log -1 --oneline
cp $W/xnu/hakios-ramoops-console.patch $R/patches/xnu/hakios-ramoops-console.patch
cp $W/make-hakios-ramoops-console.py $W/gen35.py $W/gen35b.py $W/gen35c.py $W/gen35f.py $W/gen35g.py $W/gen35h.py $W/gen35i.py $W/gen36.py $W/gen36b.py $W/gen39.py $W/gen40.py $W/gen41.py $W/gen43.py $W/gen44.py $R/patches/
cd $R && git status --short
echo generated
