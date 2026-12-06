#!/usr/bin/env python3
"""v36b: applied after gen35..gen36 (notes/cpu/v36b-build.md). Less ring volume: the K-ipi / K-gicr block (about 450 bytes) is
repeated every 60 pulses instead of every 10 (still at pulses 1..3, when cpu1 reaches step 7 and when the IPI SPI base is set).
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()
a = '\t\t\tif (once || hk_pulses <= 3 || (hk_pulses % 10) == 0) {\n'
b = '\t\t\tif (once || hk_pulses <= 3 || (hk_pulses % 60) == 0) {   /* v36b: every 60 pulses (was 10) */\n'
assert t.count(a) == 1, t.count(a)
t = t.replace(a, b)
src.write_text(t)
print('gen36b applied')
