#!/usr/bin/env python3
"""v35h: the board copy of UniXNU ArmCpu (drivers/ArmCpu/ArmCpu.cpp of UniXNU's tree, ArmCpu 696e092, BSD-2-Clause-Patent) with a
small documented change for MT6897 (notes/cpu/v35h-build.md):

v35g run 1: two CPUs online, but no IPI was ever taken (`ipi sent=2 taken=0`, the two self-SGIs; no SGI ever pending). ArmCpu
already has the fallback for boards whose ICC_SGI1R_EL1 generates nothing (armcpu-spi-ipi=1: software-pended SPIs, one per core,
routed with GICD_IROUTER), but it hard-codes INTIDs 1008..1015, and this GIC has GICD_TYPER.ITLinesNumber 30 (0x79051e): INTIDs
up to 991 only.

1. armcpu-spi-ipi-base=<INTID> (default 1008 = unchanged): the first of the 8 SPIs used for IPIs; accepted when 32 <= base and
   base + 8 <= the GIC's INTID count (checked against GICD_TYPER once the distributor is mapped; otherwise the IPI SPIs are not
   configured and armcpu_spi_ipi_base reads 0).
2. Diagnostics, read only by the kernel's K-smp lines: armcpu_last_ipi (the last value written: the ICC_SGI1R_EL1 word, or
   (1 << 63) | INTID for an SPI IPI), armcpu_last_ipi_core (the sender's logical id), armcpu_spi_ipi_base, and per logical core the
   readback of its IPI SPI after spiIpiConfigure (armcpu_spi_ipi_cfg[i]: bit 0 group 1, bit 1 enabled, bit 2 edge, bits 8..15
   priority) and its GICD_IROUTER (armcpu_spi_ipi_router[i]).
Usage: make-armcpu-v35h.py SRC_ArmCpu.cpp DST_ArmCpu.cpp
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('static bool gSpiIpi = false;                // boot-arg armcpu-spi-ipi=1: IPIs are software-pended SPIs 1008+core routed to that core (ICC_SGI1R_EL1 generates nothing on this board)\n',
    'static bool gSpiIpi = false;                // boot-arg armcpu-spi-ipi=1: IPIs are software-pended SPIs 1008+core routed to that core (ICC_SGI1R_EL1 generates nothing on this board)\n'
    '// HakiOS v35h (MT6897): armcpu-spi-ipi-base=<INTID> moves the 8 IPI SPIs (this GIC has INTIDs up to 991 only), plus read-only records.\n'
    'static uint32_t gIpiSpiBase = 1008;\n'
    'extern "C" {\n'
    'volatile uint64_t armcpu_last_ipi = 0;         // the last ICC_SGI1R_EL1 value, or (1 << 63) | INTID of the SPI pended\n'
    'volatile uint32_t armcpu_last_ipi_core = 0, armcpu_spi_ipi_base = 0;\n'
    'volatile uint32_t armcpu_spi_ipi_cfg[8];        // per logical core after spiIpiConfigure: bit 0 group 1, 1 enabled, 2 edge, 8..15 priority\n'
    'volatile uint64_t armcpu_spi_ipi_router[8];\n'
    '}\n')
rep('static const uint32_t kIpiSpiBase = 1008;   // INTIDs 1008..1015 stand for \'IPI to logical core 0..7\'\n',
    '// (v35h: gIpiSpiBase replaces the constant kIpiSpiBase = 1008; INTIDs base..base+7 stand for \'IPI to logical core 0..7\')\n')
rep('''static void spiIpiConfigure (uintptr_t dist, uint32_t core, uint64_t aff)
{
  const uint32_t id = kIpiSpiBase + core;
''', '''static void spiIpiConfigure (uintptr_t dist, uint32_t core, uint64_t aff)
{
  const uint32_t id = gIpiSpiBase + core;
  // v35h: only SPIs this GIC has (GICD_TYPER.ITLinesNumber); otherwise nothing is configured and the base reads 0.
  if (gIpiSpiBase < 32 || gIpiSpiBase + 8 > ((read32 (dist, 4) & 31) + 1) * 32) { armcpu_spi_ipi_base = 0; return; }
  armcpu_spi_ipi_base = gIpiSpiBase;
''')
rep('''  write32 (dist, 0x100 + (id / 32) * 4, 1U << (id % 32));
  __asm__ volatile ("dsb sy" ::: "memory");
}

static void spiIpiSend (uintptr_t dist, uint32_t core)
{
  const uint32_t id = kIpiSpiBase + core;
''', '''  write32 (dist, 0x100 + (id / 32) * 4, 1U << (id % 32));
  __asm__ volatile ("dsb sy" ::: "memory");
  // v35h: readback (bit 0 group 1, 1 enabled, 2 edge, 8..15 priority) and the route, for the kernel's K-smp lines.
  armcpu_spi_ipi_cfg[core & 7] = ((read32 (dist, 0x80 + (id / 32) * 4) >> (id % 32)) & 1U) |
                                 (((read32 (dist, 0x100 + (id / 32) * 4) >> (id % 32)) & 1U) << 1) |
                                 (((read32 (dist, 0xc00 + (id / 16) * 4) >> ((id % 16) * 2 + 1)) & 1U) << 2) |
                                 (static_cast<uint32_t> (*reinterpret_cast<volatile uint8_t *> (dist + 0x400 + id)) << 8);
  armcpu_spi_ipi_router[core & 7] = *reinterpret_cast<volatile uint64_t *> (dist + 0x6000 + 8ULL * id);
}

static void spiIpiSend (uintptr_t dist, uint32_t core)
{
  const uint32_t id = gIpiSpiBase + core;
  armcpu_last_ipi = (1ULL << 63) | id;   // v35h
''')
rep('''  gSpiIpi = spiIpi == 1;
''', '''  gSpiIpi = spiIpi == 1;
  unsigned spiBase = 1008;   // v35h
  if (PE_parse_boot_argn ("armcpu-spi-ipi-base", &spiBase, sizeof (spiBase)) && spiBase >= 32 && spiBase <= 1012) { gIpiSpiBase = spiBase; }
''')
rep('''    } else if (gSpiIpi && (id & 0xffffff) >= kIpiSpiBase && (id & 0xffffff) < kIpiSpiBase + 8) {''',
    '''    } else if (gSpiIpi && (id & 0xffffff) >= gIpiSpiBase && (id & 0xffffff) < gIpiSpiBase + 8) {''')
rep('''  armcpu_ipi_sent = armcpu_ipi_sent + 1;
  if (gSpiIpi) { spiIpiSend (gDist, peer->logicalId & 7); return; }
  __asm__ volatile ("dsb ishst; msr icc_sgi1r_el1, %0; isb" :: "r" (sgi) : "memory");''',
    '''  armcpu_ipi_sent = armcpu_ipi_sent + 1;
  armcpu_last_ipi_core = logicalId;   // v35h
  if (gSpiIpi) { spiIpiSend (gDist, peer->logicalId & 7); return; }
  armcpu_last_ipi = sgi;              // v35h: the exact ICC_SGI1R_EL1 value
  __asm__ volatile ("dsb ishst; msr icc_sgi1r_el1, %0; isb" :: "r" (sgi) : "memory");''')
assert 'kIpiSpiBase +' not in t and '>= kIpiSpiBase' not in t and 'kIpiSpiBase + 8' not in t, 'a kIpiSpiBase use is left'
open(dst, 'w').write(t)
print('ArmCpu v35h written')
