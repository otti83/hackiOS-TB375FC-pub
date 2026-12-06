#!/usr/bin/env python3
"""HakiOS v119b (own): take the v118 shader cache warm-up back out (v118b: it ran, 2310 files / 45 MiB in 1 s, and the
gesture's first frames did not change), then the v119 journal gate. usage: v119b-nowarm.py <metal-plugin dir>"""
import re, subprocess, sys
from pathlib import Path
d = Path(sys.argv[1])
p = d / 'NativeMaliMetalPlugin.mm'
s = p.read_text()
if 'cacheWarmThread' in s:
    s, n1 = re.subn(r'// HakiOS v118: mwarm=1.*?\n(id openDevice\(unsigned port\) \{\n)', r'\1', s, count=1, flags=re.S)
    s, n2 = re.subn(r'                if \(char w\[4\]; device && server && bootArgValue\("mwarm".*?\n                \}\n', '', s, count=1, flags=re.S)
    assert n1 == 1 and n2 == 1 and 'cacheWarmThread' not in s and 'gWarmDir' not in s, (n1, n2)
    p.write_text(s)
print('v119b: warm-up removed')
subprocess.run([sys.executable, str(Path(__file__).with_name('v119-journal.py')), str(d)], check=True)
