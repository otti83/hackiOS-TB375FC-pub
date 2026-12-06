#!/usr/bin/env python3
"""HakiOS v48 on top of v47 (1ec07c9).
1. GopFramebuffer: registerService publishes IOMFBDisplayRefresh (native_legacy_set_refresh_properties) at sheng-vsync >= 60, not only > 60.
   Without it no vsync client registers (selector 72), so the vsync timer never armed (v39..v47: arm 0 tick 0) and the render server paced
   itself. getRefreshAttributes is unchanged (at 60 Hz the generic slot 301 already reports 1/60 s). The tick and its gaps are logged by
   the existing K-disp2 lines (vsync events arm/tick, tick gaps).
2. Menu (scripts/v48-menu.sh from v47): new non-default m8v = m8g with sheng-vsync=120 (publishes and ticks at 120 Hz: the v47 path, for
   comparison). Default m8g unchanged (sheng-vsync=60, hgpu-mhz=820, 300 s).
The source cache flush stays (v47 K-fc2's PAR read failed, F=1: no proof the source is non-cacheable).
Usage: v48-patch.py <device repo>"""
import sys
root = sys.argv[1]
p = root + '/drivers/GopFramebuffer/NativeLegacyDisplay.cpp'
s = open(p).read()
a = '        if(primary && hz>60 && hz<=240)native_legacy_set_refresh_properties(this);'
assert s.count(a) == 1
s = s.replace(a, '        if(primary && hz>=60 && hz<=240)native_legacy_set_refresh_properties(this);   // HakiOS v48: also at 60 Hz (was > 60)')
open(p, 'w').write(s)

p = root + '/scripts/v47-menu.sh'
t = open(p).read()


def rep(a, b):
    global t
    assert t.count(a) == 1, a[:80]
    t = t.replace(a, b)


rep('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v48: v47 menu + non-default m8v = m8g with sheng-vsync=120. DEFAULT m8g (vsync published at 60 Hz by the v48 display).\n')
rep("m8g_args = m8g_args.replace(' hgpu-mhz=502', ' hgpu-mhz=820', 1)   # v47: OPP 36 (820 MHz)\n",
    "m8g_args = m8g_args.replace(' hgpu-mhz=502', ' hgpu-mhz=820', 1)   # v47: OPP 36 (820 MHz)\n"
    "assert m8g_args.count(' sheng-vsync=60 ') == 1, m8g_args\n"
    "m8v_args = m8g_args.replace(' sheng-vsync=60 ', ' sheng-vsync=120 ', 1)   # v48\n"
    "assert len(m8v_args) < 1000, len(m8v_args)\n")
rep("'HakiOS v47 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz (OPP 36), 300 s", "'HakiOS v48 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz, vsync 60 Hz published, 300 s")
i = t.index("       + entry('m8', ")
t = t[:i] + "       + entry('m8v', 'HakiOS v48 = m8g with sheng-vsync=120 (refresh published and vsync ticks at 120 Hz) (back after ~315 s)', m8v_args)\n" + t[i:]
rep("assert dflt in ('s8',", "assert dflt in ('m8v', 's8',")
open(root + '/scripts/v48-menu.sh', 'w').write(t)
print('v48 patch applied')
