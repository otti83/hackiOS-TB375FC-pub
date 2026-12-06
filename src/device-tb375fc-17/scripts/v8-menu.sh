#!/bin/bash
# HakiOS v8 (UniXNU-Build): rewrite a built payload's unixnu.toml into the three-entry confirmation menu.
#   v8-menu.sh PAYLOAD.img a|b|c
# Entry ids/titles: a "A: wfi=1 (WFI test)", b "B: hakios-wdt=0 (WDT test)", c "C: PSCI reset at k3=60 s (reset test)";
# the argument picks the default entry
# (the 5 s auto-boot target). Restart / Power off stay. Only unixnu.toml changes; kernel, ADT, RAM disk are shared.
set -euo pipefail
IMG=$1
DEF=$2
[ "$DEF" = a ] || [ "$DEF" = b ] || [ "$DEF" = c ]
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" "$DEF" <<'PY'
import re, sys
src, dst, default = sys.argv[1:4]
t = open(src).read()
m = re.search(r'\[\[entry\]\]\nid = "xnu"\ntitle = "[^"]*"\ntype = "xnu"\npath = "([^"]+)"\ninitrd = "([^"]+)"\nargs = "([^"]+)"\n', t)
assert m, 'xnu entry not found'
path, initrd, args = m.groups()
assert ' wfi=1 ' in f' {args} ' and 'hakios-wdt' not in args, args
args_b = re.sub(r'\bwfi=1\b', 'wfi=0', args) + ' hakios-wdt=0'
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
args_c = re.sub(r'\bwfi=1\b', 'wfi=0', args) + ' hakios-test-reset=60'
new = (entry('a', 'A: wfi=1 (WFI test)', args) + entry('b', 'B: hakios-wdt=0 (WDT test)', args_b)
       + entry('c', 'C: PSCI reset at k3=60 s (reset test)', args_c))
t = t[:m.start()] + new + t[m.end():]
t = t.replace('default = "xnu"', f'default = "{default}"')
assert f'default = "{default}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
