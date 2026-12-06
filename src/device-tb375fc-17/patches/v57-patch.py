#!/usr/bin/env python3
r'''HakiOS v57 on top of v56 (2d87270): the kernel is the v56 one; what changes is the Metal plug-in (scripts/v57-plugin-patches.py, called from
scripts/build-metal-plugin.sh) and the menus.
  mq=1  (boot-arg, off by default)  every Metal command queue of the render server shares ONE VkQueue = one CSF group: the render job and the presenter's blit
                                    job no longer sit in two groups (v56: g1 render / g2 blit, same address space; 0.7 and 2.9 ms gaps at each switch).
  mpl=1 (boot-arg, off by default)  one log line per render pass in the unlock window (load/store ops, target, draws before the pass).
Menus: v57 = v56 (defaults unchanged, hperf=7, no DRAM); v57q = v57 + mq=1; v57l = v57 + mpl=1.
Usage: v57-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/scripts/build-metal-plugin.sh'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:80]
    s = s.replace(a, b)


rep('UP="$ADRENO" REV=d6ca655 bash "$OUT/src/metal-plugin/m2v-patches/apply.sh" "$M2V"\n',
    'UP="$ADRENO" REV=d6ca655 bash "$OUT/src/metal-plugin/m2v-patches/apply.sh" "$M2V"\n'
    '# v57: M2V_MAX_QUEUES in the runtime\'s queue plan (inert unless the plug-in\'s boot-arg mq=1 sets it)\n'
    'python3 "$HERE/v57-plugin-patches.py" rust "$M2V"\n')
rep('SIZE_GLUE=${SIZE_GLUE:-1}\n',
    '# v57 (own; notes/display/v57-findings.md): boot-args mq=1 (one VkQueue) and mpl=1 (a log line per render pass); both off without the boot-arg\n'
    'if [ "${V57_PATCH:-1}" = 1 ]; then python3 "$HERE/v57-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi\n'
    'SIZE_GLUE=${SIZE_GLUE:-1}\n')
open(p, 'w').write(s)

t = open(root + '/scripts/v56-menu.sh').read()
a = "m8g_args = m8g_args + ' hperf=7'"
assert t.count(a) == 1
base = t.replace("'HakiOS v56 ", "'HakiOS v57 ")
base = base.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v57: the v56 menu, defaults unchanged (sched-wait=1, hperf=7); the new plug-in knobs mq / mpl are off.\n', 1)
open(root + '/scripts/v57-menu.sh', 'w').write(base)
q = base.replace(a, "m8g_args = m8g_args + ' hperf=7 mq=1'").replace("'HakiOS v57 ", "'HakiOS v57q ").replace('(hperf=7:', '(mq=1: render and blit share one VkQueue / CSF group; hperf=7:')
q = q.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v57q: the v57 menu with mq=1.\n', 1)
open(root + '/scripts/v57q-menu.sh', 'w').write(q)
l = base.replace(a, "m8g_args = m8g_args + ' hperf=7 mpl=1'").replace("'HakiOS v57 ", "'HakiOS v57l ").replace('(hperf=7:', '(mpl=1: a log line per render pass in the unlock window; hperf=7:')
l = l.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v57l: the v57 menu with mpl=1.\n', 1)
open(root + '/scripts/v57l-menu.sh', 'w').write(l)
print('v57 patch applied')
