#!/usr/bin/env python3
r"""v43: applied after gen41 (notes/cpu/v43-build.md; there is no gen42: v42 did not change the kernel tree). reviewer v42 review 2.
Item 1: the display's ownership of the framebuffer, recorded under hk_lock, and no later re-attach of the HakiOS screen log.
  v42's take-over called PE_initialize_console(.., kPEDisableScreen); initialize_screen() ends in boot_progress_bind()
  (video_console.c), i.e. hakios_bp_bind(), which set hk_fb back to the console's Device VA right after the yield had released it and
  repainted (shipped disassembly). Now:
  - hakios_screen_yield() takes hk_lock (at most 50 ms, as before), releases hk_fb and records hk_fb_owner = 1 ("the display owns the
    buffer; no drawing was in progress") while holding it; without the lock in 50 ms it still releases hk_fb but records 2 (handover
    failure: the display must not start its write-combining path). A later call that gets the lock upgrades 2 to 1 only if the
    display has not looked yet (it reads the owner once, right after its first prepare_scanout).
  - hakios_bp_bind() refuses, under hk_lock, once hk_fb_owner != 0 (counted; one ring line).
  - hakios_screen_owner() returns the owner state for the display.
Item 3: hakios_request_stop(reason): the display asks for the existing STOP (the pulse calls hk_exit at its next tick, before the
  kick: STOP line, hold, PSCI SYSTEM_RESET, TOPRGU backstop), when its fast-copy helper cannot be confirmed stopped.
Usage: gen43.py [make-hakios-ramoops-console.py] (default: the Windows mirror, as gen41.py)
"""
import sys
from pathlib import Path
src = Path(sys.argv[1] if len(sys.argv) > 1 else
           '/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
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


assert 'hk_fb_owner' not in t, 'gen43 applied twice'

# the owner state and the stop request, right after hk_fb (before the bind, the yield and the pulse)
rep('''static volatile uint8_t *hk_fb;
''', '''static volatile uint8_t *hk_fb;
/* v43 (gen43.py): who owns the framebuffer. 0 the screen log may draw; 1 handed to the iOS display while holding hk_lock (no drawing in
 * progress); 2 handed over without the lock in 50 ms (handover failure). Written under hk_lock (or, for 2, after waiting for it);
 * hakios_bp_bind refuses once it is not 0. hk_stop_request: a reason the pulse turns into a STOP at its next tick. */
static uint32_t hk_fb_owner, hk_fb_owner_read, hk_rebind_refused;
static const char *hk_stop_request;
''')
# the bind refuses after the hand-over
rep('''    if (!hk_lock()) {
        return;
    }
    hk_fb = (volatile uint8_t *)base;
    hk_w = w;''', '''    if (!hk_lock()) {
        return;
    }
    if (__atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE) != 0) {   /* v43: the display owns the buffer: no re-attach */
        uint32_t n = __atomic_add_fetch(&hk_rebind_refused, 1, __ATOMIC_RELAXED);
        hk_unlock();
        if (n == 1) {
            hakios_prz_puts("[HAKIOS-XNU] screen: re-attach refused (the iOS display owns the framebuffer)\\n");
        }
        return;
    }
    hk_fb = (volatile uint8_t *)base;
    hk_w = w;''')
# the yield records the owner under the lock
rep('''    if (yield == 0 || hk_fb == NULL) {
        return;
    }
    hakios_prz_puts("[HAKIOS-XNU] screen: the GOP framebuffer is handed to the iOS display (screen log stops; ring log continues)\\n");
    {
        /* v35 review fix 1: under hk_lock (every draw outside an exit holds it), waiting at most 50 ms; an exit keeps hk_busy for
         * good, and its own drawing reads hk_fb once per hk_fill/hk_text, so storing NULL without the lock is then still safe. */
        uint64_t t0 = hk_now(), lim = hk_hz() / 20;
        int locked;
        while (!(locked = hk_lock()) && hk_now() - t0 < lim) {
        }
        __atomic_store_n(&hk_fb, (volatile uint8_t *)NULL, __ATOMIC_RELEASE);
        if (locked) {
            hk_unlock();
        }
    }''', '''    if (yield == 0) {
        return;                     /* the screen log keeps the buffer: owner stays 0 (the display then uses no WC path) */
    }
    if (__atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE) == 1) {
        return;                     /* v43: handed over already (prepare_scanout runs before every frame) */
    }
    if (hk_fb != NULL) {
        hakios_prz_puts("[HAKIOS-XNU] screen: the GOP framebuffer is handed to the iOS display (screen log stops; ring log continues)\\n");
    }
    {
        /* v35 review fix 1: under hk_lock (every draw outside an exit holds it), waiting at most 50 ms; an exit keeps hk_busy for
         * good, and its own drawing reads hk_fb once per hk_fill/hk_text, so storing NULL without the lock is then still safe.
         * v43: the owner is recorded with the release: 1 under the lock, 2 when the lock was not had in 50 ms (2 becomes 1 at a
         * later call only while the display has not read the owner yet). */
        uint64_t t0 = hk_now(), lim = hk_hz() / 20;
        int locked;
        while (!(locked = hk_lock()) && hk_now() - t0 < lim) {
        }
        __atomic_store_n(&hk_fb, (volatile uint8_t *)NULL, __ATOMIC_RELEASE);
        if (locked) {
            if (!__atomic_load_n(&hk_fb_owner_read, __ATOMIC_ACQUIRE) || hk_fb_owner == 0) {
                __atomic_store_n(&hk_fb_owner, 1, __ATOMIC_RELEASE);
            }
            hk_unlock();
        } else if (__atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE) == 0) {
            __atomic_store_n(&hk_fb_owner, 2, __ATOMIC_RELEASE);
            hakios_prz_puts("[HAKIOS-XNU] screen: hand-over without the screen lock in 50 ms (the display keeps its uncached path)\\n");
        }
    }''')
# the owner query and the stop request
rep('''void hakios_screen_yield(void);
''', '''void hakios_screen_yield(void);
uint32_t hakios_screen_owner(void);
void hakios_request_stop(const char *reason);

/* v43: the owner as the display sees it, read once after its first prepare_scanout (from then on a 2 is not upgraded). */
uint32_t
hakios_screen_owner(void)
{
    __atomic_store_n(&hk_fb_owner_read, 1, __ATOMIC_RELEASE);
    return __atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE);
}

/* v43: the first request wins; the pulse ends the run with it at its next tick (the existing STOP: hold, PSCI SYSTEM_RESET). */
void
hakios_request_stop(const char *reason)
{
    const char *none = NULL;
    if (__atomic_compare_exchange_n(&hk_stop_request, &none, reason, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
        hakios_prz_puts("[HAKIOS-XNU] STOP requested: ");
        hakios_prz_puts(reason);
        hakios_prz_puts("\\n");
    }
}
''')
# the pulse: a requested stop, checked with the other deadlines before the kick
rep('''    if (hk_limit_s != 0 && now - hk_t0 > (uint64_t)hk_limit_s * hz) {''', '''    {
        const char *req = __atomic_load_n(&hk_stop_request, __ATOMIC_ACQUIRE);   /* v43 (gen43.py) */
        if (req != NULL) {
            hk_reason[0] = 0;
            hk_cat(hk_reason, HK_COLS, "requested: ");
            hk_cat(hk_reason, HK_COLS, req);
            hk_exit(hk_reason);
        }
    }
    if (hk_limit_s != 0 && now - hk_t0 > (uint64_t)hk_limit_s * hz) {''')
src.write_text(t)
print('gen43 applied to', src)

# ---- v43 (coordinator, after v42 run 1): which kernel waits end by their timer (core4: ~10 M timer IRQs, 98 % < 100 us apart,
# interrupted thread pid 0). thread_timer_expire() (sched_prim.c) counts per core every wait that ends by its deadline, and how many of
# them are clock_delay_until's (IODelay / IOSleep / delay(): XNU blocks on a timer there when cpu_idle_latency is 0, which ArmCpu leaves
# it at), and every 256th one samples the woken thread: tid, wait event and the return addresses of its saved kernel stack (fp chain
# from machine.kstackptr, bounded by its kernel stack). The package prints them unslid (K-tmr, one core per line).
TEXP_DECL = (
    '/* HakiOS v43 (gen43.py): timer-ended waits per core; every 256th, the woken thread (tid, event, saved kernel return addresses). */\n'
    '#define HK_TEXP_FRAMES 10\n'
    'uint32_t hakios_texp_count[8], hakios_texp_delay[8];\n'
    'uint64_t hakios_texp_tid[8], hakios_texp_event[8], hakios_texp_lr[8][HK_TEXP_FRAMES];\n'
    'extern vm_offset_t kernel_stack_size;\n'
    '\n'
    'void\n'
    'thread_timer_expire(void *p0, __unused void *p1)\n')
TEXP_BODY = (
    '\tthread_lock(thread);\n'
    '\n'
    '\t{\t/* HakiOS v43 (gen43.py) */\n'
    '\t\tuint32_t hc = (uint32_t)cpu_number() & 7;\n'
    '\t\tuint32_t hn = ++hakios_texp_count[hc];\n'
    '\t\tif (thread->wait_event == (event64_t)(uintptr_t)&clock_delay_until) {\n'
    '\t\t\thakios_texp_delay[hc]++;\n'
    '\t\t}\n'
    '\t\tif ((hn & 0xff) == 0) {\n'
    '\t\t\thakios_texp_tid[hc] = thread_tid(thread);\n'
    '\t\t\thakios_texp_event[hc] = (uint64_t)thread->wait_event;\n'
    '\t\t\tfor (int hi = 0; hi < HK_TEXP_FRAMES; hi++) {\n'
    '\t\t\t\thakios_texp_lr[hc][hi] = 0;\n'
    '\t\t\t}\n'
    '\t\t\tif (thread->kernel_stack != 0 && thread->continuation == NULL && thread->machine.kstackptr != NULL) {\n'
    '\t\t\t\tarm_kernel_saved_state_t *hss = &((thread_kernel_state_t)thread->machine.kstackptr)->machine.ss;\n'
    '\t\t\t\tuintptr_t lo = thread->kernel_stack, top = lo + kernel_stack_size, fp = (uintptr_t)hss->fp;\n'
    '\t\t\t\thakios_texp_lr[hc][0] = hss->lr;\n'
    '\t\t\t\tfor (int hi = 1; hi < HK_TEXP_FRAMES && fp >= lo && fp + 16 <= top && (fp & 15) == 0; hi++) {\n'
    '\t\t\t\t\tuintptr_t nfp = ((const uint64_t *)fp)[0];\n'
    '\t\t\t\t\thakios_texp_lr[hc][hi] = ((const uint64_t *)fp)[1];\n'
    '\t\t\t\t\tif (nfp <= fp) {\n'
    '\t\t\t\t\t\tbreak;\n'
    '\t\t\t\t\t}\n'
    '\t\t\t\t\tfp = nfp;\n'
    '\t\t\t\t}\n'
    '\t\t\t}\n'
    '\t\t}\n'
    '\t}\n'
    '\n'
    '\tif (thread->wait_timer_armed) {\n')
anchor = "# v35c (gen35c.py): sleh_irq calls hakios_bp_irq_exit() right after the registered interrupt handler returned.\n"
assert t.count(anchor) == 1
code = ("# v43 (gen43.py): thread_timer_expire samples the woken thread (K-tmr).\n"
        "edit('osfmk/kern/sched_prim.c', " + repr('void' + chr(10) + 'thread_timer_expire(void *p0, __unused void *p1)' + chr(10)) + ", " + repr(TEXP_DECL) + ")" + chr(10) +
        "edit('osfmk/kern/sched_prim.c', " + repr(chr(9) + 'thread_lock(thread);' + chr(10) + chr(10) + chr(9) + 'if (thread->wait_timer_armed) {' + chr(10)) + ", " + repr(TEXP_BODY) + ")" + chr(10))
t = t.replace(anchor, code + anchor)
src.write_text(t)
print('gen43: sched_prim.c edits added')
