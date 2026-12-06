#!/usr/bin/env python3
"""scripts/v44-menu.sh from scripts/v42-menu.sh: m8f removed (reviewer v43: the family can cancel/return the swap before the helper stop
is confirmed); DEFAULT m8g now stops at 300 s (hakios-stop-after=300); new m8t = m8g + htspin=1 (touch SPI wait without IODelay(1))."""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()
def rep(a, b):
    global t
    assert t.count(a) == 1, a[:80]
    t = t.replace(a, b)
rep('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v44: v42 menu without m8f; DEFAULT m8g with hakios-stop-after=300; new m8t = m8g + htspin=1. notes/cpu/v44-build.md.\n')
rep("m8f_args = m8g_args + ' gopfb-fastcopy=1'\n", '')
rep("assert len(m8f_args) < 1000 and 'gopfb' not in m8g_args, len(m8f_args)\n", '')
rep("s8_args = s4_args", "# v44: m8g stops at 300 s; m8t adds htspin=1\n"
    "assert m8g_args.count(f' hakios-stop-after={stop} ') == 1, m8g_args\n"
    "m8g_args = m8g_args.replace(f' hakios-stop-after={stop} ', ' hakios-stop-after=300 ', 1)\n"
    "m8t_args = m8g_args + ' htspin=1'\n"
    "assert len(m8t_args) < 1000 and 'gopfb' not in m8t_args, len(m8t_args)\n"
    "s8_args = s4_args")
i = t.index("new = (entry('m8f'")
j = t.index("       + entry('m8', ", i)
t = t[:i] + "new = (entry('m8g', 'HakiOS v44 GPU COMPOSITING ON 8 CPUs, SGI IPIs, 300 s (per-core timer counters K-tmr) (back after ~315 s)', m8g_args)\n" \
    "       + entry('m8t', 'HakiOS v44 = m8g + htspin=1 (touch SPI wait without IODelay) (back after ~315 s)', m8t_args)\n" + t[j:].replace("       + entry('m8', ", "       + entry('m8', ", 1)
i = t.index("       + entry('m8g', f'HakiOS v41")
j = t.index('\n', i) + 1
t = t[:i] + t[j:]
rep("dflt = os.environ.get('DEFAULT', 'm8g'); assert dflt in ('m8f', 's8',", "dflt = os.environ.get('DEFAULT', 'm8g'); assert dflt in ('m8t', 's8',")
open(dst, 'w').write(t)
print('v44 menu written')
