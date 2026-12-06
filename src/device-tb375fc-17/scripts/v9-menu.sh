#!/bin/bash
# HakiOS v9 (UniXNU-Build): rewrite a built payload's unixnu.toml into the v9 menu.
#   v9-menu.sh PAYLOAD.img
# Entries: n "HakiOS v9 (normal)" = the board's args (v7's configuration, default, 5 s auto-boot),
#          b "B: hakios-wdt=0 (WDT test)" = + hakios-wdt=0, c "C: PSCI reset at k3=60 s (reset test)" = + hakios-test-reset=60,
#          then Restart / Power off. Only unixnu.toml changes.
set -euo pipefail
IMG=$1
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" <<'PY'
import re, sys
src, dst = sys.argv[1:3]
t = open(src).read()
m = re.search(r'\[\[entry\]\]\nid = "xnu"\ntitle = "[^"]*"\ntype = "xnu"\npath = "([^"]+)"\ninitrd = "([^"]+)"\nargs = "([^"]+)"\n', t)
assert m, 'xnu entry not found'
path, initrd, args = m.groups()
assert 'hakios-wdt' not in args and 'hakios-test-reset' not in args, args
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
new = (entry('n', 'HakiOS v9 (normal)', args)
       + entry('b', 'B: hakios-wdt=0 (WDT test)', args + ' hakios-wdt=0')
       + entry('c', 'C: PSCI reset at k3=60 s (reset test)', args + ' hakios-test-reset=60'))
t = t[:m.start()] + new + t[m.end():]
t = t.replace('default = "xnu"', 'default = "n"')
assert 'default = "n"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
