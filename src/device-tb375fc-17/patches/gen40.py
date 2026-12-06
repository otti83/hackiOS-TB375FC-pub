#!/usr/bin/env python3
r"""v40: applied after gen35..gen36b and gen39 (notes/cpu/v40-build.md). Two parts:

A. **Inline asm audit** (reviewer, v40 review 1, item 1+2). The kernel is a Mach-O arm64 target: for its assembler ';' starts a
   COMMENT (the statement separator is "%%"), so every instruction after the first ';' of an inline asm string was silently dropped.
   In the shipped v39/v40 kernels `isb; mrs %0, cntvct_el0` was just ISB and the output register was whatever the compiler had there.
   reviewer found hakios_before_wfi+0xe4 = ISB, ISB, SUB (no MRS), and v38's K-tb "anomalies" equal the address of _hk_out_owner.
   So the "low CNTVCT/CNTPCT reads" of v37 (core7 offset), v38 (K-tb, the -6.86e10 header value) and v39 (K-xc) were OUR bug, not the
   hardware or EL2. Every asm string of the generated pe_init.c with ';' is rewritten here to "\n\t" separators (or a builtin), and the
   shipped binary is checked instruction by instruction (notes/cpu/v40-build.md, asm audit). Affected before this fix (pe_init.c):
   hk_out_enter's ring-wait deadline (garbage "now": the 10 ms bound was not guaranteed), K-smp first-idle vct/pct, K-tb (v38), K-xc
   (v39/v40), the self-SGI probe (no DAIF mask, garbage timings), K-ipi/K-gicr timing reads.
B. K-xc rebuilt on correct reads (review items 1+3):
 1. Reads: __builtin_arm_isb + __builtin_arm_rsr64("CNTVCT_EL0"), as hk_now() (whose MRS the disassembly shows).
 2. (T, R) under a sequence lock: single writer (the pulse, interrupts masked, one core R); T and R are relaxed atomics on both sides;
    seq odd while writing, release fence, data, even with release; reader: acquire seq, data, acquire fence, relaxed re-read of seq.
 3. Signed differences. |d| >= 2^30 ticks are "jumps", kept out of the minima, counted separately for lag (idle side, own slot) and
    lead (pulse side), with the last value of each.
 4. Own steps between idle passes: signed; < 0 = back (most negative step), >= 2^30 = fwd.
 5. Report every 10 s: a header + one line per core (232 B lines were cut with 2 or 4 cores).
"""
import re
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
    """Replace t[start marker .. end marker) by b (T-converted)."""
    global t
    i = t.index(T(start))
    j = t.index(T(end), i)
    t = t[:i] + T(b) + t[j:]


rep('/* v39 (gen39.py): cross-core CNTVCT consistency (hakios-smp=1). The pulse publishes one word (T << 3) | its core; each other core\n',
    '/* v39/v40 (gen39.py, gen40.py): cross-core CNTVCT consistency (hakios-smp=1). The pulse publishes (T, its core) under a sequence lock\n'
    ' * (v40; v39 packed (T << 3) | core into one word); each other core\n')
rep(r'''static volatile uint64_t hk_xc_tc;
static volatile uint64_t hk_xc_core_t[8];
static uint64_t hk_xc_seen[8], hk_xc_n[8], hk_xc_m[8], hk_xc_self[8], hk_vct_last[8], hk_vct_back[8];
static int64_t hk_xc_lag_min[8], hk_xc_lead_min[8], hk_vct_back_max[8];
static uint32_t hk_xc_ref_mask;''', r'''static uint64_t hk_xc_seq, hk_xc_t, hk_xc_r;   /* v40: (T, R) under a sequence lock, all accessed atomically (gen40.py) */
static uint64_t hk_xc_core_t[8];
static uint64_t hk_xc_seen[8], hk_xc_n[8], hk_xc_m[8], hk_xc_self[8], hk_vct_last[8], hk_vct_back[8], hk_vct_fwd[8];
static int64_t hk_xc_lag_min[8], hk_xc_lead_min[8], hk_vct_back_max[8];
static uint32_t hk_xc_ref_mask;
static uint64_t hk_xc_lag_jump[8], hk_xc_lead_jump[8];   /* v40: samples outside +-2^30 ticks: idle side (lag) and pulse side (lead) */
static int64_t hk_xc_lag_jump_last[8], hk_xc_lead_jump_last[8];
#define HK_XC_SANE (1LL << 30)
/* v40: one CNTVCT read (the builtin emits ISB + MRS; inline asm with ';' did not, see gen40.py). */
static inline uint64_t
hk_vct_read(void)
{
    __builtin_arm_isb(0xf);
    return __builtin_arm_rsr64("CNTVCT_EL0");
}''')

# core side
cut('''        uint64_t s = __atomic_load_n(&hk_xc_tc, __ATOMIC_ACQUIRE), v;   /* one word: (T << 3) | pulse core */''',
    '''    if (hk_core_first[c] == 0) {   /* v35: this core's first idle */''',
    r'''        uint64_t s1 = __atomic_load_n(&hk_xc_seq, __ATOMIC_ACQUIRE), v;   /* v40: sequence lock, even = (T, R) complete */
        if (s1 != 0 && (s1 & 1) == 0 && s1 != hk_xc_seen[c]) {
            uint64_t tp = __atomic_load_n(&hk_xc_t, __ATOMIC_RELAXED), rp = __atomic_load_n(&hk_xc_r, __ATOMIC_RELAXED);
            __atomic_thread_fence(__ATOMIC_ACQUIRE);
            if (__atomic_load_n(&hk_xc_seq, __ATOMIC_RELAXED) == s1) {   /* not rewritten meanwhile */
                hk_xc_seen[c] = s1;
                if ((uint32_t)rp == c) {
                    hk_xc_self[c]++;                  /* the pulse ran on this core: no cross-core information */
                } else {
                    v = hk_vct_read();
                    int64_t d = (int64_t)(v - tp);
                    if (d <= -HK_XC_SANE || d >= HK_XC_SANE) {
                        hk_xc_lag_jump[c]++;
                        hk_xc_lag_jump_last[c] = d;
                    } else {
                        if (hk_xc_n[c] == 0 || d < hk_xc_lag_min[c]) {
                            hk_xc_lag_min[c] = d;
                        }
                        hk_xc_n[c]++;
                    }
                }
            }
        }
        v = hk_vct_read();
        if (hk_vct_last[c] != 0) {
            int64_t step = (int64_t)(v - hk_vct_last[c]);   /* v40: signed */
            if (step < 0) {
                hk_vct_back[c]++;
                if (step < hk_vct_back_max[c]) {
                    hk_vct_back_max[c] = step;          /* the most negative step */
                }
            } else if (step >= HK_XC_SANE) {
                hk_vct_fwd[c]++;
            }
        }
        hk_vct_last[c] = v;
        __atomic_store_n(&hk_xc_core_t[c], v, __ATOMIC_RELEASE);
    }
''')

# pulse side
cut('''/* v39 (gen39.py): the pulse side of the cross-core check, interrupts masked''',
    '''static void
hk_xc_report(uint32_t n)''',
    r'''/* v40 (gen40.py): the pulse side of the cross-core check, interrupts masked (one core R throughout, the only writer of (T, R)):
 * "lead" for every other core, then (T, R) under the sequence lock for the other cores to consume. */
static void
hk_xc_pulse(uint32_t n)
{
    boolean_t ie = ml_set_interrupts_enabled(FALSE);
    uint32_t r = hk_core() & 7;

    hk_xc_ref_mask |= 1u << r;
    for (uint32_t c = 0; c < n; c++) {
        uint64_t ct = __atomic_load_n(&hk_xc_core_t[c], __ATOMIC_ACQUIRE), p;
        if (ct == 0 || c == r) {
            continue;
        }
        p = hk_vct_read();
        int64_t d = (int64_t)(p - ct);
        if (d <= -HK_XC_SANE || d >= HK_XC_SANE) {
            hk_xc_lead_jump[c]++;
            hk_xc_lead_jump_last[c] = d;
            continue;
        }
        if (hk_xc_m[c] == 0 || d < hk_xc_lead_min[c]) {
            hk_xc_lead_min[c] = d;
        }
        hk_xc_m[c]++;
    }
    {
        uint64_t s = __atomic_load_n(&hk_xc_seq, __ATOMIC_RELAXED);
        __atomic_store_n(&hk_xc_seq, s + 1, __ATOMIC_RELAXED);   /* odd: writing */
        __atomic_thread_fence(__ATOMIC_RELEASE);
        __atomic_store_n(&hk_xc_t, hk_vct_read(), __ATOMIC_RELAXED);
        __atomic_store_n(&hk_xc_r, (uint64_t)r, __ATOMIC_RELAXED);
        __atomic_store_n(&hk_xc_seq, s + 2, __ATOMIC_RELEASE);   /* even: complete */
    }
    ml_set_interrupts_enabled(ie);
}

''')

# report: header + one core per line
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
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-xc: c");
        hk_cat_dec(l, sizeof(l) - 1, c);
        hk_cat(l, sizeof(l) - 1, " lag ");
        hk_cat_sdec(l, sizeof(l) - 1, hk_xc_n[c] ? hk_xc_lag_min[c] : 0);
        hk_cat(l, sizeof(l) - 1, " n");
        hk_cat_dec(l, sizeof(l) - 1, hk_xc_n[c]);
        hk_cat(l, sizeof(l) - 1, "+self");
        hk_cat_dec(l, sizeof(l) - 1, hk_xc_self[c]);
        hk_cat(l, sizeof(l) - 1, " jump");
        hk_cat_dec(l, sizeof(l) - 1, hk_xc_lag_jump[c]);
        if (hk_xc_lag_jump[c] != 0) {
            hk_cat(l, sizeof(l) - 1, "(");
            hk_cat_sdec(l, sizeof(l) - 1, hk_xc_lag_jump_last[c]);
            hk_cat(l, sizeof(l) - 1, ")");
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
        hk_cat(l, sizeof(l) - 1, "; back ");
        hk_cat_dec(l, sizeof(l) - 1, hk_vct_back[c]);
        if (hk_vct_back[c] != 0) {
            hk_cat(l, sizeof(l) - 1, "(");
            hk_cat_sdec(l, sizeof(l) - 1, hk_vct_back_max[c]);
            hk_cat(l, sizeof(l) - 1, ")");
        }
        hk_cat(l, sizeof(l) - 1, " fwd ");
        hk_cat_dec(l, sizeof(l) - 1, hk_vct_fwd[c]);
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
}

''')

# A. the asm audit fix: every inline asm string with ';' gets "\n\t" separators (in the make script's raw C text: backslash-n backslash-t)
asm = re.compile(r'(__asm__ volatile \(\s*")([^"]*)(")')
fixed = []


def sep(m):
    body = m.group(2)
    if ';' not in body:
        return m.group(0)
    new = re.sub(r'\s*;\s*', r'\\n\\t', body)
    fixed.append((body, new))
    return m.group(1) + new + m.group(3)


t = asm.sub(sep, t)
for b, n in fixed:
    print('asm fixed:', b, '->', n)
assert not re.search(r'__asm__ volatile \(\s*"[^"]*;[^"]*"', t)
src.write_text(t)
print('gen40 applied (%d asm strings fixed)' % len(fixed))
