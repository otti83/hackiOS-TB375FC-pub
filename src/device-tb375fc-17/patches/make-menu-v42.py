#!/usr/bin/env python3
"""Writes scripts/v42-menu.sh from scripts/v41-menu.sh (rev 2, reviewer v42 review items 1 and 4): DEFAULT m8g (SGI IPIs; v41g ran 600 s
clean) and the new non-default m8f = m8g + gopfb-fastcopy=1; m8, m8g and every other entry unchanged (args and titles). The rev 1
entry m8fr (early retire) is gone."""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('#!/bin/bash\n', '''#!/bin/bash
# HakiOS v42 (UniXNU-Build): v41 menu with DEFAULT m8g (8 CPUs, SGI IPIs; v41g ran 600 s clean) + the new non-default m8f = m8g +
#   gopfb-fastcopy=1 (board GopFramebuffer v42: confirmed write-combining scanout taken over from the console and the thumbnail reader,
#   NEON copy in 4 row bands on 4 threads). m8 (SPI IPIs), m8g and every other entry byte-identical (args and titles). notes/cpu/v42-build.md.
''')
rep('''m8g_args = m8_args.replace(' armcpu-spi-ipi=1 armcpu-spi-ipi-base=984', '', 1)
''', '''m8g_args = m8_args.replace(' armcpu-spi-ipi=1 armcpu-spi-ipi-base=984', '', 1)
# v42: the fast copy on top of m8g (SGI IPIs save the 41 bytes of the SPI arguments).
m8f_args = m8g_args + ' gopfb-fastcopy=1'
assert len(m8f_args) < 1000 and 'gopfb' not in m8g_args, len(m8f_args)
''')
rep('''new = (entry('m8', ''', '''new = (entry('m8f', f'HakiOS v42 FAST COPY (not default until reviewed): m8g + gopfb-fastcopy=1 (confirmed WC scanout, NEON copy in 4 bands) (back after ~{back} s)', m8f_args)
       + entry('m8', ''')
rep('''dflt = os.environ.get('DEFAULT', 'm8'); assert dflt in ('s8', 'm8', 'm8g',''', '''dflt = os.environ.get('DEFAULT', 'm8g'); assert dflt in ('m8f', 's8', 'm8', 'm8g',''')
open(dst, 'w').write(t)
print('v42 menu script written:', dst)
