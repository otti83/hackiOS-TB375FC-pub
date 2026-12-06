#!/bin/bash
# HakiOS v11w (UniXNU-Build): rewrite a built payload's unixnu.toml into the v11w menu.
#   v11w-menu.sh PAYLOAD.img                 (the device menu, default entry w)
#   DEFAULT=n|w EXTRA="..." STOP=30 HOLD=5 STALL=45 v11w-menu.sh PAYLOAD.img   (QEMU copies: timings and extra args on w)
# The board's args (v9: ... hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150) become
#   n: ... wfi=0 hakios-stall=45 hakios-stop-after=60 hakios-hold=15                 (exactly v11's entry n)
#   w: ... wfi=1 hakios-stall=45 hakios-stop-after=60 hakios-hold=15 hakios-idle=1   (idle: cpu_idle WFIs, cpus=1)
# Entries: w "HakiOS v11w (idle: WFI on, back to Android after ~75 s)" (default, 5 s auto-boot), n (v11 normal),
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
assert 'hakios-wdt' not in args and 'hakios-test' not in args and 'hakios-hold' not in args and 'hakios-idle' not in args, args
assert ' hakios-panic-reset=0' in args and ' hakios-stop-after=150' in args and ' hakios-stall=45' in args, args
assert ' wfi=0' in args and ' cpus=1' in args, args
args = (args.replace(' hakios-panic-reset=0', '').replace(' hakios-stop-after=150', f' hakios-stop-after={stop} hakios-hold={hold}')
        .replace(' hakios-stall=45', f' hakios-stall={stall}'))
w_args = args.replace(' wfi=0', ' wfi=1') + ' hakios-idle=1' + (' ' + extra if extra else '')
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
new = (entry('w', f'HakiOS v11w (idle: WFI on, back to Android after ~{int(stop) + int(hold)} s)' + (f' [{extra}]' if extra else ''), w_args)
       + entry('n', f'HakiOS v11 (normal, no idle, back to Android after ~{int(stop) + int(hold)} s)', args))
t = t[:m.start()] + new + t[m.end():]
dflt = os.environ.get('DEFAULT', 'w'); assert dflt in ('n', 'w'), dflt
t = t.replace('default = "xnu"', f'default = "{dflt}"')
assert f'default = "{dflt}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
