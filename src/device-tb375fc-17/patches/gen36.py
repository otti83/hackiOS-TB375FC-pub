#!/usr/bin/env python3
"""v36: applied after gen35..gen35i (notes/cpu/v36-build.md).

The K-sgi self-SGI probe now runs only with hakios-irqsample=1 (it ran with hakios-smp=1 since v35h). The new GPU-composition entry
m2 uses hakios-smp=1 alone (the 10 s "smp:" lines, K-smp, K-ipi/K-gicr) and no longer sends a self-SGI; v35i's s (which has
hakios-irqsample=1) behaves as before.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()
a = '\t\thk_sgi_probe();                      /* v35h: once per core (masks IRQs itself, writes the ring after) */\n'
b = ('\t\tif (hk_irqs_arg == 1) {             /* v36 (gen36.py): the self-SGI probe only with hakios-irqsample=1 */\n'
     '\t\t\thk_sgi_probe();                  /* v35h: once per core (masks IRQs itself, writes the ring after) */\n\t\t}\n')
assert t.count(a) == 1, t.count(a)
t = t.replace(a, b)
src.write_text(t)
print('gen36 applied')
