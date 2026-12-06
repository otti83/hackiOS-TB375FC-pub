"""v11: the TOPRGU MODE value in the kernel becomes the preloader's own 0x2200007D (EN 0x01, EXTPOL 0x02 clear?,
EXTEN 0x04, IRQ 0x08, 0x10, 0x20, DUAL 0x40 as observed on this board: MODE=0x7D in the preloader's RGU log), instead
of 0x22000081 (bit 7 is not DDR reserve on MT6897, and EXTEN was missing). See notes/review-wdt/SYNTHESIS.md.
LENGTH, RESTART and the store order are unchanged. Only K1 (start_first_cpu) and hk_backstop write MODE.
The FD's DarwinBoot pre-K1 arms still write 0x22000081 (FD unchanged); K1 overrides them, so a hang before K1 still
takes the old path (known residual risk)."""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''    DAIF masked, latched once; the TOPRGU BACKSTOP is armed (LENGTH hold+10 s, RESTART 0x1971, MODE 0x22000081, dsb);''',
    '''    DAIF masked, latched once; the TOPRGU BACKSTOP is armed (LENGTH hold+10 s, RESTART 0x1971, MODE 0x2200007D (v11), dsb);''')
rep('''    resets the board. Nothing writes MODE=0x22000000 (watchdog off) any more; hakios-panic-reset is retired.
''', '''    resets the board. Nothing writes MODE=0x22000000 (watchdog off) any more; hakios-panic-reset is retired.
v11 (notes/review-wdt/SYNTHESIS.md): every kernel MODE write (K1, hk_backstop) is 0x2200007D, the preloader's own
    value (EN, EXTEN, IRQ, DUAL, ...): the first expiry goes to ATF (wdt_isr, AEE), a second one is a hardware reset.
    0x22000081 was wrong here (bit 7 is not DDR reserve on MT6897; EXTEN missing). The FD's DarwinBoot pre-K1 arms
    still write 0x22000081 (FD unchanged); K1 overrides them, so a hang before K1 still takes the old path.
''')
rep('''		hk_wdt[0] = 0x22000081u;                        /* MODE: key | 0x80 | EN (IRQ off: a direct reset) */''',
    '''		hk_wdt[0] = 0x2200007du;                        /* MODE (v11): key | 0x7d, the preloader's own value (EN, EXTEN, IRQ, DUAL) */''')
rep('''	 * RESTART, MODE key|0x80|EN. Nothing kicks it. Then marker K1, physical. */''',
    '''	 * RESTART, MODE key|0x7d (v11: the preloader's own value, EN|EXTEN|IRQ|DUAL; was key|0x80|EN). The FD's DarwinBoot
	 * arms (still key|0x81) are overridden here. Nothing kicks it. Then marker K1, physical. */''')
rep('''	movz	w10, #0x0081
	movk	w10, #0x2200, lsl #16''', '''	movz	w10, #0x007d
	movk	w10, #0x2200, lsl #16''')
rep('#define HK_VER "v10"', '#define HK_VER "v11"')
assert '0x22000081u' not in t and '#0x0081' not in t
src.write_text(t)
print('gen11: ok')
