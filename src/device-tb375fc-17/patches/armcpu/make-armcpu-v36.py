#!/usr/bin/env python3
"""v36: applied to the v35i board copy of ArmCpu (make-armcpu-v35h.py, then make-armcpu-v35i.py). notes/cpu/v36-build.md.

spiIpiConfigure (run by every core from its own initCPU) read-modify-writes distributor words that several IPI SPIs share:
GICD_IGROUPR (32 INTIDs per word), GICD_ICFGR (16 per word) and GICD_IPRIORITYR (4 per word, written whole). With INTIDs 984..991
all eight IPI SPIs sit in the same IGROUPR word and two ICFGR words, so two cores starting at the same time (cpus=4, cores 2 and 3
come up from separate start threads) can lose each other's bits. Fix: one spin lock (a test-and-set word, interrupts already masked
in initCPU on a secondary; on the boot CPU it is taken with interrupts masked too) around the whole configuration, and the priority
written per byte instead of the whole IPRIORITYR word (it no longer rewrites the neighbours' priorities).
Usage: make-armcpu-v36.py SRC(v35i ArmCpu.cpp) DST
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''static void spiIpiConfigure (uintptr_t dist, uint32_t core, uint64_t aff)
{
  const uint32_t id = gIpiSpiBase + core;
''', '''static volatile uint32_t gSpiIpiCfgLock = 0;   // HakiOS v36: serializes spiIpiConfigure (shared IGROUPR/ICFGR words)

static void spiIpiConfigureLocked (uintptr_t dist, uint32_t core, uint64_t aff);
static void spiIpiConfigure (uintptr_t dist, uint32_t core, uint64_t aff)
{
  uint64_t daif;
  __asm__ volatile ("mrs %0, daif; msr daifset, #3" : "=r" (daif) :: "memory");
  while (__atomic_exchange_n (&gSpiIpiCfgLock, 1U, __ATOMIC_ACQUIRE) != 0) { __asm__ volatile ("yield" ::: "memory"); }
  spiIpiConfigureLocked (dist, core, aff);
  __atomic_store_n (&gSpiIpiCfgLock, 0U, __ATOMIC_RELEASE);
  __asm__ volatile ("msr daif, %0" :: "r" (daif) : "memory");
}

static void spiIpiConfigureLocked (uintptr_t dist, uint32_t core, uint64_t aff)
{
  const uint32_t id = gIpiSpiBase + core;
''')
rep('''  write32 (dist, 0x400 + (id / 4) * 4, 0x80808080);
''', '''  *reinterpret_cast<volatile uint8_t *> (dist + 0x400 + id) = 0x80;   // v36: this SPI's priority byte only
''')
open(dst, 'w').write(t)
print('ArmCpu v36 written')
