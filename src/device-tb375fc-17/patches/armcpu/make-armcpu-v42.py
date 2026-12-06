#!/usr/bin/env python3
"""v42: ArmCpu timer-interrupt diagnostics (counting only). notes/cpu/v42-build.md section 4. Applied to the v41 board copy (A-D).

v41g run 1 (and v39, v40): core4 (the first A715) took ~13.6 M virtual-timer interrupts in 600 s (~23 kHz), core5 ~0.9 M, the others
7 k-0.2 M. Per core this adds, around rtclock_intr():
  fast      timer interrupts < 100 us after this core's previous one
  disabled  CNTV_CTL.ENABLE clear on entry (ISTATUS is then UNKNOWN: counted apart, reviewer v42 review item 6)
  masked    enabled but CNTV_CTL.IMASK set on entry
  spurious  enabled, unmasked and CNTV_CTL.ISTATUS clear on entry (the condition was not met: a stale/raced interrupt)
  past      after rtclock_intr() returned, the timer is enabled, unmasked and CNTV_CVAL <= CNTVCT (XNU left a deadline that is already
            due: the next interrupt is immediate -> a storm)
  pid/tid   every 65536th timer interrupt of a core: the interrupted task's pid (task_pid: -1 without a BSD process) and thread id
The package prints them (K-tmr line, patches/v42-display-probe.py). Cost: two MRS + one counter read before, two MRS + one counter read
after each timer interrupt.
Usage: make-armcpu-v42.py SRC DST
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''void ArmCpu::interrupt (void)
{''', '''// HakiOS v42 (patches/armcpu/make-armcpu-v42.py): virtual-timer interrupt diagnostics, per logical core. Counting only.
extern "C" {
volatile uint32_t armcpu_tmr_fast[8], armcpu_tmr_spurious[8], armcpu_tmr_past[8], armcpu_tmr_disabled[8], armcpu_tmr_masked[8];
volatile uint64_t armcpu_tmr_last[8], armcpu_tmr_tid[8];
volatile int32_t armcpu_tmr_pid[8];
}
extern "C" int task_pid (task_t);
extern "C" uint64_t thread_tid (thread_t);
static void timerDiagEnter (unsigned c)
{
  uint64_t ctl, frequency;
  __asm__ volatile ("mrs %0, cntv_ctl_el0" : "=r" (ctl));
  __asm__ volatile ("mrs %0, cntfrq_el0" : "=r" (frequency));
  const uint64_t now = counter ();
  if ((ctl & 1) == 0) { armcpu_tmr_disabled[c] = armcpu_tmr_disabled[c] + 1; }          // ENABLE clear: ISTATUS is UNKNOWN
  else if ((ctl & 2) != 0) { armcpu_tmr_masked[c] = armcpu_tmr_masked[c] + 1; }       // IMASK set
  else if ((ctl & 4) == 0) { armcpu_tmr_spurious[c] = armcpu_tmr_spurious[c] + 1; }   // enabled, unmasked, condition not met
  if (armcpu_tmr_last[c] != 0 && now - armcpu_tmr_last[c] < frequency / 10000) { armcpu_tmr_fast[c] = armcpu_tmr_fast[c] + 1; }
  armcpu_tmr_last[c] = now;
  if ((armcpu_core_timer[c] & 0xffff) == 0) {
    armcpu_tmr_pid[c] = task_pid (current_task ());
    armcpu_tmr_tid[c] = thread_tid (current_thread ());
  }
}
static void timerDiagExit (unsigned c)
{
  uint64_t ctl, cval;
  __asm__ volatile ("mrs %0, cntv_ctl_el0" : "=r" (ctl));
  __asm__ volatile ("mrs %0, cntv_cval_el0" : "=r" (cval));
  if ((ctl & 3) == 1 && static_cast<int64_t> (cval - counter ()) <= 0) { armcpu_tmr_past[c] = armcpu_tmr_past[c] + 1; }
}

void ArmCpu::interrupt (void)
{''')
rep('''      armcpu_core_timer[logicalId & 7] = armcpu_core_timer[logicalId & 7] + 1;
      armcpu_irq_phase=2;
      rtclock_intr (0);
      armcpu_irq_phase=3;''', '''      armcpu_core_timer[logicalId & 7] = armcpu_core_timer[logicalId & 7] + 1;
      timerDiagEnter (logicalId & 7);   // v42
      armcpu_irq_phase=2;
      rtclock_intr (0);
      armcpu_irq_phase=3;
      timerDiagExit (logicalId & 7);    // v42''')
assert not __import__('re').search(r'__asm__ volatile \("[^"]*;', t), 'a ";" inside an asm string'
open(dst, 'w').write(t)
print('armcpu v42 written:', dst)
