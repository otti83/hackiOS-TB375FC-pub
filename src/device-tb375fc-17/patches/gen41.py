#!/usr/bin/env python3
r"""v41: applied after gen40 (notes/cpu/v41-build.md). reviewer v40 review 2, item 3: the pulse reported the idle side's K-xc
statistics (lag min, samples, self, jumps, back, fwd) with plain loads while that core's idle path was updating them. Now each core
publishes a consistent snapshot of its idle-side statistics under its own sequence lock (single writer: the core itself, interrupts
masked on the idle path; fields are relaxed atomics; seq odd while writing), and the report copies a snapshot (acquire seq, fields,
acquire fence, re-read seq; up to 4 tries, else "busy") before printing. The lead side is written and read by the pulse only.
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


def cut(start, end, b):
    global t
    i = t.index(T(start))
    j = t.index(T(end), i)
    t = t[:i] + T(b) + t[j:]


rep('''#define HK_XC_SANE (1LL << 30)
''', '''#define HK_XC_SANE (1LL << 30)
/* v41 (gen41.py): the idle side's statistics of core c, published as one consistent snapshot under hk_xc_pseq[c] (odd while writing). */
struct hk_xc_idle {
    uint64_t n, self, jump, back, fwd;
    int64_t lag_min, jump_last, back_max;
};
static struct hk_xc_idle hk_xc_pub[8];
static uint64_t hk_xc_pseq[8];
static void
hk_xc_publish(uint32_t c)   /* the core itself, interrupts masked (idle path) */
{
    struct hk_xc_idle *p = &hk_xc_pub[c];
    uint64_t s = __atomic_load_n(&hk_xc_pseq[c], __ATOMIC_RELAXED);
    __atomic_store_n(&hk_xc_pseq[c], s + 1, __ATOMIC_RELAXED);
    __atomic_thread_fence(__ATOMIC_RELEASE);
    __atomic_store_n(&p->n, hk_xc_n[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->self, hk_xc_self[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->jump, hk_xc_lag_jump[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->back, hk_vct_back[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->fwd, hk_vct_fwd[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->lag_min, hk_xc_lag_min[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->jump_last, hk_xc_lag_jump_last[c], __ATOMIC_RELAXED);
    __atomic_store_n(&p->back_max, hk_vct_back_max[c], __ATOMIC_RELAXED);
    __atomic_store_n(&hk_xc_pseq[c], s + 2, __ATOMIC_RELEASE);
}
static int
hk_xc_snapshot(uint32_t c, struct hk_xc_idle *o)   /* any core: 1 = consistent copy */
{
    const struct hk_xc_idle *p = &hk_xc_pub[c];
    for (int tries = 0; tries < 4; tries++) {
        uint64_t s1 = __atomic_load_n(&hk_xc_pseq[c], __ATOMIC_ACQUIRE);
        if (s1 & 1) {
            continue;
        }
        o->n = __atomic_load_n(&p->n, __ATOMIC_RELAXED);
        o->self = __atomic_load_n(&p->self, __ATOMIC_RELAXED);
        o->jump = __atomic_load_n(&p->jump, __ATOMIC_RELAXED);
        o->back = __atomic_load_n(&p->back, __ATOMIC_RELAXED);
        o->fwd = __atomic_load_n(&p->fwd, __ATOMIC_RELAXED);
        o->lag_min = __atomic_load_n(&p->lag_min, __ATOMIC_RELAXED);
        o->jump_last = __atomic_load_n(&p->jump_last, __ATOMIC_RELAXED);
        o->back_max = __atomic_load_n(&p->back_max, __ATOMIC_RELAXED);
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (__atomic_load_n(&hk_xc_pseq[c], __ATOMIC_RELAXED) == s1) {
            return 1;
        }
    }
    return 0;
}
''')
rep('''        hk_vct_last[c] = v;
        __atomic_store_n(&hk_xc_core_t[c], v, __ATOMIC_RELEASE);
    }
''', '''        hk_vct_last[c] = v;
        __atomic_store_n(&hk_xc_core_t[c], v, __ATOMIC_RELEASE);
        hk_xc_publish(c);   /* v41: the report reads this snapshot only */
    }
''')
cut('''static void
hk_xc_report(uint32_t n)''',
    '''/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse''',
    r'''static void
hk_xc_report(uint32_t n)
{
    char l[232];

    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-xc: CNTVCT vs the pulse core, ticks, |d| < 2^30 only (>= 0: no skew detected within the delivery delay); pulse cores mask ");
    hk_cat_dec(l, sizeof(l) - 1, hk_xc_ref_mask);
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    for (uint32_t c = 0; c < n; c++) {
        struct hk_xc_idle s;
        int ok = hk_xc_snapshot(c, &s);   /* v41: one consistent copy of core c's idle-side statistics */
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-xc: c");
        hk_cat_dec(l, sizeof(l) - 1, c);
        if (!ok) {
            hk_cat(l, sizeof(l) - 1, " idle snapshot busy");
        } else {
            hk_cat(l, sizeof(l) - 1, " lag ");
            hk_cat_sdec(l, sizeof(l) - 1, s.n ? s.lag_min : 0);
            hk_cat(l, sizeof(l) - 1, " n");
            hk_cat_dec(l, sizeof(l) - 1, s.n);
            hk_cat(l, sizeof(l) - 1, "+self");
            hk_cat_dec(l, sizeof(l) - 1, s.self);
            hk_cat(l, sizeof(l) - 1, " jump");
            hk_cat_dec(l, sizeof(l) - 1, s.jump);
            if (s.jump != 0) {
                hk_cat(l, sizeof(l) - 1, "(");
                hk_cat_sdec(l, sizeof(l) - 1, s.jump_last);
                hk_cat(l, sizeof(l) - 1, ")");
            }
        }
        hk_cat(l, sizeof(l) - 1, "; lead ");
        hk_cat_sdec(l, sizeof(l) - 1, hk_xc_m[c] ? hk_xc_lead_min[c] : 0);
        hk_cat(l, sizeof(l) - 1, " n");
        hk_cat_dec(l, sizeof(l) - 1, hk_xc_m[c]);
        hk_cat(l, sizeof(l) - 1, " jump");
        hk_cat_dec(l, sizeof(l) - 1, hk_xc_lead_jump[c]);
        if (hk_xc_lead_jump[c] != 0) {
            hk_cat(l, sizeof(l) - 1, "(");
            hk_cat_sdec(l, sizeof(l) - 1, hk_xc_lead_jump_last[c]);
            hk_cat(l, sizeof(l) - 1, ")");
        }
        if (ok) {
            hk_cat(l, sizeof(l) - 1, "; back ");
            hk_cat_dec(l, sizeof(l) - 1, s.back);
            if (s.back != 0) {
                hk_cat(l, sizeof(l) - 1, "(");
                hk_cat_sdec(l, sizeof(l) - 1, s.back_max);
                hk_cat(l, sizeof(l) - 1, ")");
            }
            hk_cat(l, sizeof(l) - 1, " fwd ");
            hk_cat_dec(l, sizeof(l) - 1, s.fwd);
        }
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
}

''')
src.write_text(t)
print('gen41 applied')
