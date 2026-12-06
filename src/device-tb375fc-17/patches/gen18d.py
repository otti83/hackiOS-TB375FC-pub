#!/usr/bin/env python3
"""v18d: flood protection of the HakiOS ring (the ramoops pmsg zone the kernel's console goes to). Applied after gen14s.py.

The v18c device run filled the whole 512 KiB ring with one repeating pair of lines ("executeRequest: request failed to start!" /
"disk1: device is not ready."), so every early line (K-ufs8, the Data mount, launchd) was lost. Generic, in the ring writer:
  1. Line collapse: hakios_prz_putc buffers a line; an identical repeat of the previous line only counts. When a different line
     arrives, and at least every 10 s from the pulse, "(last line repeated N times)" is written. Lines over 240 bytes go out raw.
     hk_reset flushes the buffer and the count before the PSCI SMC, so the last words survive.
  2. Keep region: at ring init (K3), the 96 KiB before the current cursor (the UEFI log, Android's run-ID line) and the 128 KiB
     after it (early boot) are written once and then skipped when the ring wraps: the writer jumps from the region's start to
     its end. The remaining ~288 KiB rotate. Android's pstore still reads the ring by start/size; the kept part sits in the middle.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''void hakios_prz_putc(char c);

void
hakios_prz_putc(char c)
{
	volatile uint32_t *h = hakios_prz_hdr;
	uint32_t at, size;

	if (h == NULL || c == '\\r') {
		return;
	}
	at = h[1];
	size = h[2];
	if (h[0] != HAKIOS_PRZ_SIG || at >= hakios_prz_cap || size > hakios_prz_cap) {
		h[0] = HAKIOS_PRZ_SIG;
		at = 0;
		size = 0;
	}
	hakios_prz_data[at] = c;
	if (++at == hakios_prz_cap) {
		at = 0;
	}
	if (size < hakios_prz_cap) {
		size++;
	}
	h[1] = at;
	h[2] = size;
}
''', '''void hakios_prz_putc(char c);

/* v18d (gen18d.py): the keep region [hk_keep_lo, hk_keep_hi) of the ring is written once; after the writer has passed its end
 * (hk_keep_armed), reaching its start jumps to its end. Set at ring init: 96 KiB before the cursor, 128 KiB after it. */
static uint32_t hk_keep_lo, hk_keep_hi, hk_keep_on, hk_keep_armed;

static void
hakios_prz_raw(char c)
{
	volatile uint32_t *h = hakios_prz_hdr;
	uint32_t at, size;

	if (h == NULL) {
		return;
	}
	at = h[1];
	size = h[2];
	if (h[0] != HAKIOS_PRZ_SIG || at >= hakios_prz_cap || size > hakios_prz_cap) {
		h[0] = HAKIOS_PRZ_SIG;
		at = 0;
		size = 0;
	}
	hakios_prz_data[at] = c;
	if (++at == hakios_prz_cap) {
		at = 0;
	}
	if (hk_keep_on) {
		if (at == hk_keep_hi) {
			hk_keep_armed = 1;
		} else if (hk_keep_armed && at == hk_keep_lo) {
			at = hk_keep_hi;          /* skip the kept early-boot region */
		}
	}
	if (size < hakios_prz_cap) {
		size++;
	}
	h[1] = at;
	h[2] = size;
}

/* v18d: line collapse. An identical repeat of the previous line only counts; the count is written when a different line comes
 * and at least every 10 s (hk_pulse), as "(last line repeated N times)". */
#define HK_LB 240
static char hk_lb[HK_LB], hk_prev[HK_LB];
static uint32_t hk_lbn, hk_prevn, hk_rep;

static void
hk_raw_n(const char *s, uint32_t n)
{
	for (uint32_t i = 0; i < n; i++) {
		hakios_prz_raw(s[i]);
	}
}

static void
hakios_prz_flush_repeats(void)
{
	if (hk_rep) {
		static const char head[] = "(last line repeated ", tail[] = " times)\\n";
		char d[12];
		uint32_t v = hk_rep, n = 0;
		hk_rep = 0;
		do {
			d[n++] = (char)('0' + v % 10);
			v /= 10;
		} while (v && n < sizeof(d));
		hk_raw_n(head, sizeof(head) - 1);
		while (n) {
			hakios_prz_raw(d[--n]);
		}
		hk_raw_n(tail, sizeof(tail) - 1);
	}
}

static int
hk_lb_same(void)
{
	for (uint32_t i = 0; i < hk_lbn; i++) {
		if (hk_lb[i] != hk_prev[i]) {
			return 0;
		}
	}
	return 1;
}

static void
hakios_prz_flush(void)
{
	hakios_prz_flush_repeats();
	if (hk_lbn) {
		hk_raw_n(hk_lb, hk_lbn);
		hk_lbn = 0;
		hk_prevn = 0;
	}
}

void
hakios_prz_putc(char c)
{
	if (hakios_prz_hdr == NULL || c == '\\r') {
		return;
	}
	if (c != '\\n') {
		if (hk_lbn < HK_LB) {
			hk_lb[hk_lbn++] = c;
			return;
		}
		/* an over-long line goes out raw, unmerged */
		hakios_prz_flush_repeats();
		hk_raw_n(hk_lb, hk_lbn);
		hk_lbn = 0;
		hk_prevn = 0;
		hk_lb[hk_lbn++] = c;
		return;
	}
	if (hk_lbn && hk_lbn == hk_prevn && hk_lb_same()) {
		hk_rep++;
		hk_lbn = 0;
		return;
	}
	hakios_prz_flush_repeats();
	hk_raw_n(hk_lb, hk_lbn);
	hakios_prz_raw('\\n');
	for (uint32_t i = 0; i < hk_lbn; i++) {
		hk_prev[i] = hk_lb[i];
	}
	hk_prevn = hk_lbn;
	hk_lbn = 0;
}
''')

rep('''	hakios_prz_hdr = (volatile uint32_t *)va;
''', '''	hakios_prz_hdr = (volatile uint32_t *)va;
	{
		/* v18d: the keep region: 96 KiB before the cursor (UEFI log, Android's run-ID line), 128 KiB after it (early boot). */
		volatile uint32_t *h = hakios_prz_hdr;
		uint32_t cur = 0, pre = 0;
		if (h[0] == HAKIOS_PRZ_SIG && h[1] < hakios_prz_cap && h[2] <= hakios_prz_cap) {
			cur = h[1];
			pre = h[2] < 0x18000u ? h[2] : 0x18000u;
		}
		if (hakios_prz_cap > 0x40000u) {
			hk_keep_lo = (cur + hakios_prz_cap - pre) % hakios_prz_cap;
			hk_keep_hi = (cur + 0x20000u) % hakios_prz_cap;
			hk_keep_armed = 0;
			hk_keep_on = 1;
		}
	}
''')

rep('''	__asm__ volatile ("msr daifset, #0xf" ::: "memory");
	if (!hk_backstop_on) {
		hk_backstop(10);
	}
	if (__atomic_exchange_n(&smc_tried, 1, __ATOMIC_ACQ_REL)) {''', '''	__asm__ volatile ("msr daifset, #0xf" ::: "memory");
	hakios_prz_flush();               /* v18d: the buffered line and the repeat count, before the reset */
	if (!hk_backstop_on) {
		hk_backstop(10);
	}
	if (__atomic_exchange_n(&smc_tried, 1, __ATOMIC_ACQ_REL)) {''')

rep('''	hk_pulses++;
''', '''	hk_pulses++;
	if ((hk_pulses % 10) == 0) {      /* v18d: a collapsed repeat count is written at least every 10 s */
		hakios_prz_flush_repeats();
	}
''')
src.write_text(t)
print('gen18d applied')
