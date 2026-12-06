#!/usr/bin/env python3
"""v35g: applied after gen35.py, gen35b.py, gen35c.py, gen35f.py (notes/cpu/v35g-build.md).

The ~1 s "stall" of v35, v35b, v35c and v35d was a false stall detection (found by reviewer): hk_pulse reads `now` once at its
entry; hk_smp_report -> hk_smp_line(l, 1) -> hk_prog_add -> hk_prog_store then sets hk_last_progress = hk_now(), later than `now`;
the stall check computed `now - hk_last_progress` in unsigned 64-bit arithmetic, which wrapped to a huge value -> "no new log line
for 150 s" -> hk_exit inside that same pulse (IRQs masked for the 15 s hold, which is also why only one IRQ was seen). With
hakios-smp=1 the first pulse's topology line always did it. Any console line written during a pulse (hakios_scr_putc -> the screen
log) could do the same; the race existed before v35 (latent).

1. (must) The stall check reads hk_last_progress once and counts it only when it is older than `now`
   (last < now && now - last > limit); the STOP reason gives the measured age ("last line N s ago").
2. The same guard for the other unsigned ages that read a stamp another context can move past `now`: the idle span of the status
   line and of the pulse's "idle:" line (hk_wfi_first, set by cpu_idle on any core) and the per-core idle span of the "smp:" line
   (hk_core_first[c]). The others (hk_t0, hk_tk3, hk_exit_t, the WFI entry/exit on the same core, the hk_out spin) are set before
   the `now` they are compared with, or on the same core with interrupts masked.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def T(s):
    out = []
    for line in s.split('\n'):
        n = 0
        while line.startswith('    '):
            line = line[4:]
            n += 1
        out.append('\t' * n + line)
    return '\n'.join(out)


def rep(a, b, n=1):
    global t
    a, b = T(a), T(b)
    assert t.count(a) == n, (t.count(a), a[:160])
    t = t.replace(a, b)


rep(r'''    if (hk_stall_s != 0 && now - hk_last_progress > (uint64_t)hk_stall_s * hz) {
        hk_reason[0] = 0;
        hk_cat(hk_reason, HK_COLS, "no new log line for ");
        hk_cat_dec(hk_reason, HK_COLS, hk_stall_s);
        hk_cat(hk_reason, HK_COLS, " s (stall); the kernel was still scheduling");
        hk_exit(hk_reason);
    }
''', r'''    {
        /* v35g (gen35g.py, reviewer): hk_last_progress may be newer than `now` (a line written during this pulse, e.g. K-smp's
         * hk_prog_add); the unsigned difference then wrapped and faked a stall. Read it once; count only an older stamp. */
        uint64_t last = __atomic_load_n(&hk_last_progress, __ATOMIC_RELAXED);
        if (hk_stall_s != 0 && last < now && now - last > (uint64_t)hk_stall_s * hz) {
            hk_reason[0] = 0;
            hk_cat(hk_reason, HK_COLS, "no new log line for ");
            hk_cat_dec(hk_reason, HK_COLS, hk_stall_s);
            hk_cat(hk_reason, HK_COLS, " s (stall; last line ");
            hk_cat_dec(hk_reason, HK_COLS, (now - last) / hz);
            hk_cat(hk_reason, HK_COLS, " s ago); the kernel was still scheduling");
            hk_exit(hk_reason);
        }
    }
''')
rep(r'''    if (hk_wfi_first != 0) {   /* v11w */
        uint64_t span = hk_now() - hk_wfi_first;
''', r'''    if (hk_wfi_first != 0) {   /* v11w */
        uint64_t wf = __atomic_load_n(&hk_wfi_first, __ATOMIC_RELAXED), tn = hk_now();
        uint64_t span = wf < tn ? tn - wf : 0;   /* v35g: no unsigned wrap */
''')
rep(r'''        uint64_t span = now - hk_wfi_first;
        line[0] = 0;
        hk_cat(line, HK_COLS, "idle: wfi=");
''', r'''        uint64_t wf = __atomic_load_n(&hk_wfi_first, __ATOMIC_RELAXED);
        uint64_t span = wf < now ? now - wf : 0;   /* v35g: no unsigned wrap */
        line[0] = 0;
        hk_cat(line, HK_COLS, "idle: wfi=");
''')
rep(r'''                uint64_t span = hk_core_first[c] ? now - hk_core_first[c] : 0;
''', r'''                uint64_t cf = __atomic_load_n(&hk_core_first[c], __ATOMIC_RELAXED);
                uint64_t span = (cf != 0 && cf < now) ? now - cf : 0;   /* v35g: no unsigned wrap */
''')
src.write_text(t)
print('gen35g applied')
