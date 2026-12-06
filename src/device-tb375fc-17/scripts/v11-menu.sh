#!/bin/bash
# HakiOS v11 (UniXNU-Build): rewrite a built payload's unixnu.toml into the v10 menu.
# v11: DEFAULT=n (the device menu, default) or DEFAULT=b (entry B, hakios-wdt=0, the expiry test) picks the default entry.
#   v11-menu.sh PAYLOAD.img                 (the device menu)
#   EXTRA="hakios-test=1" STOP=30 HOLD=5 STALL=45 v11-menu.sh PAYLOAD.img   (QEMU test copies only: changed timings and
#   extra args on the default entry; the device menu uses the defaults STOP=60 HOLD=15 STALL=45 and no EXTRA)
# The board's args (v9: ... hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150) become
#   ... wfi=0 hakios-stall=45 hakios-stop-after=60 hakios-hold=15   (hakios-panic-reset is retired in v10)
# Entries: n "HakiOS v10 (normal, back to Android after ~75 s)" (default, 5 s auto-boot),
#          b "B: hakios-wdt=0 (watchdog expiry test)" = + hakios-wdt=0 (never kicked after K1; STOP still resets by PSCI),
#          then Restart / Power off. Only unixnu.toml changes.
set -euo pipefail
IMG=$1
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" "${EXTRA:-}" "${STOP:-60}" "${HOLD:-15}" "${STALL:-45}" <<'PY'
import os, re, sys
src, dst, extra, stop, hold, stall = sys.argv[1:7]
t = open(src).read()
m = re.search(r'\[\[entry\]\]\nid = "xnu"\ntitle = "[^"]*"\ntype = "xnu"\npath = "([^"]+)"\ninitrd = "([^"]+)"\nargs = "([^"]+)"\n', t)
assert m, 'xnu entry not found'
path, initrd, args = m.groups()
assert 'hakios-wdt' not in args and 'hakios-test' not in args and 'hakios-hold' not in args, args
assert ' hakios-panic-reset=0' in args and ' hakios-stop-after=150' in args and ' hakios-stall=45' in args, args
args = (args.replace(' hakios-panic-reset=0', '').replace(' hakios-stop-after=150', f' hakios-stop-after={stop} hakios-hold={hold}')
        .replace(' hakios-stall=45', f' hakios-stall={stall}'))
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
n_args = args + (' ' + extra if extra else '')
new = (entry('n', f'HakiOS v11 (normal, back to Android after ~{int(stop) + int(hold)} s)' + (f' [{extra}]' if extra else ''), n_args)
       + entry('b', 'B: hakios-wdt=0 (watchdog expiry test)', args + ' hakios-wdt=0'))
t = t[:m.start()] + new + t[m.end():]
dflt = os.environ.get('DEFAULT', 'n'); assert dflt in ('n', 'b'), dflt
t = t.replace('default = "xnu"', f'default = "{dflt}"')
assert f'default = "{dflt}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
