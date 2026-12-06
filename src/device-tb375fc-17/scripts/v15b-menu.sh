#!/bin/bash
# HakiOS v15 (UniXNU-Build): rewrite a built payload's unixnu.toml into the v15 menu.
#   v15b-menu.sh PAYLOAD.img                 (the device menu, default entry s)
#   DEFAULT=s|u|w UFS=0|4 EXTRA="..." STOP=30 HOLD=5 STALL=45 v15b-menu.sh PAYLOAD.img   (QEMU copies)
# The board's args (v9: ... hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150) become
#   s: ... wfi=1 hakios-stall=45 hakios-stop-after=90  hakios-hold=15 hakios-idle=1 hakios-ufs=4   (S2: Mt6897Ufs read-only block device; stop-after 90)
#   u: the v14s probe (hakios-ufs=2)
#   w: ... wfi=1 hakios-stall=45 hakios-stop-after=600 hakios-hold=15 hakios-idle=1                (v12's long run)
# Then Restart / Power off. Only unixnu.toml changes.
set -euo pipefail
IMG=$1
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" "${EXTRA:-}" "${STOP:-90}" "${HOLD:-15}" "${STALL:-45}" "${UFS:-4}" <<'PY'
import os, re, sys
src, dst, extra, stop, hold, stall, ufs = sys.argv[1:8]
t = open(src).read()
m = re.search(r'\[\[entry\]\]\nid = "xnu"\ntitle = "[^"]*"\ntype = "xnu"\npath = "([^"]+)"\ninitrd = "([^"]+)"\nargs = "([^"]+)"\n', t)
assert m, 'xnu entry not found'
path, initrd, args = m.groups()
assert 'hakios-wdt' not in args and 'hakios-test' not in args and 'hakios-hold' not in args and 'hakios-idle' not in args, args
assert 'hakios-ufs' not in args, args
assert ' hakios-panic-reset=0' in args and ' hakios-stop-after=150' in args and ' hakios-stall=45' in args, args
assert ' wfi=0' in args and ' cpus=1' in args, args
base = args.replace(' hakios-panic-reset=0', '').replace(' hakios-stall=45', f' hakios-stall={stall}').replace(' wfi=0', ' wfi=1')
u_args = base.replace(' hakios-stop-after=150', f' hakios-stop-after={stop} hakios-hold={hold}') + ' hakios-idle=1' + f' hakios-ufs={ufs}' + (' ' + extra if extra else '')
w_args = base.replace(' hakios-stop-after=150', f' hakios-stop-after=600 hakios-hold={hold}') + ' hakios-idle=1'
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
new = (entry('s', f'HakiOS v15b (S2: Mt6897Ufs read-only block device v15b: IOMedia + per-MiB verify, idle, back to Android after ~{int(stop) + int(hold)} s)' + (f' [ufs={ufs} {extra}]' if (extra or ufs != "4") else ''), u_args)
       + entry('u', 'HakiOS v14s (UFS init + S1 diagnostics + GPT probe, read-only)', u_args.replace(f' hakios-ufs={ufs}', ' hakios-ufs=2'))
       + entry('w', 'HakiOS v12 (idle: WFI on, 10 min long run, back to Android after ~615 s)', w_args))
t = t[:m.start()] + new + t[m.end():]
dflt = os.environ.get('DEFAULT', 's'); assert dflt in ('s', 'u', 'w'), dflt
t = t.replace('default = "xnu"', f'default = "{dflt}"')
assert f'default = "{dflt}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
