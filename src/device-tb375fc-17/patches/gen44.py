#!/usr/bin/env python3
r"""v44: applied after gen43 (reviewer v43 review, safety). The thread_timer_expire sampler no longer reads any other thread's stack, fp/lr,
tid or event for publishing: it keeps two per-core counters only, counted on a successful timeout wakeup (clear_wait_internal returned
KERN_SUCCESS): waits ended by their timer, and how many of them were clock_delay_until waits (IODelay/IOSleep/delay; the event is read
from the thread under its lock before the wakeup).
Usage: gen44.py [make-hakios-ramoops-console.py]
"""
import sys
from pathlib import Path
src = Path(sys.argv[1] if len(sys.argv) > 1 else
           '/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()
lines = t.split('\n')
idx = [i for i, l in enumerate(lines) if l.startswith("edit('osfmk/kern/sched_prim.c', ")]
assert len(idx) == 2 and idx[1] == idx[0] + 1, idx
DECL = ('/* HakiOS v44 (gen44.py): per core, waits ended by their timer (successful timeout wakeups) and how many of them were\n'
        ' * clock_delay_until waits (IODelay/IOSleep/delay). Counters only. */\n'
        'uint32_t hakios_texp_count[8], hakios_texp_delay[8];\n'
        '\n'
        'void\n'
        'thread_timer_expire(void *p0, __unused void *p1)\n')
OLD = '\tif (thread->wait_timer_armed) {\n\t\tthread->wait_timer_armed = false;\n\t\tclear_wait_internal(thread, THREAD_TIMED_OUT);\n'
NEW = ('\tif (thread->wait_timer_armed) {\n\t\tthread->wait_timer_armed = false;\n'
       '\t\t{\t/* HakiOS v44 (gen44.py) */\n'
       '\t\t\tconst int hk_delay = thread->wait_event == (event64_t)(uintptr_t)&clock_delay_until;\n'
       '\t\t\tif (clear_wait_internal(thread, THREAD_TIMED_OUT) == KERN_SUCCESS) {\n'
       '\t\t\t\tuint32_t hc = (uint32_t)cpu_number() & 7;\n'
       '\t\t\t\thakios_texp_count[hc]++;\n'
       '\t\t\t\tif (hk_delay) {\n'
       '\t\t\t\t\thakios_texp_delay[hc]++;\n'
       '\t\t\t\t}\n'
       '\t\t\t}\n'
       '\t\t}\n')
lines[idx[0]] = ("edit('osfmk/kern/sched_prim.c', " + repr('void\nthread_timer_expire(void *p0, __unused void *p1)\n') + ', ' + repr(DECL) + ')')
lines[idx[1]] = "edit('osfmk/kern/sched_prim.c', " + repr(OLD) + ', ' + repr(NEW) + ')'
t = '\n'.join(lines)
t = t.replace('# v43 (gen43.py): thread_timer_expire samples the woken thread (K-tmr).',
              '# v43 (gen43.py) / v44 (gen44.py): thread_timer_expire counts timer-ended waits per core (counters only).', 1)
src.write_text(t)
print('gen44 applied to', src)
