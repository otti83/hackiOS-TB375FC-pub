#!/bin/bash
# HakiOS v16b (UniXNU-Build; the v16 menu with the v16b title): rewrite a built payload's unixnu.toml into the v16 menu.
#   v16b-menu.sh PAYLOAD.img                 (the device menu, default entry s5)
#   DEFAULT=s5|s|u|w UFS=0|4|5 EXTRA="..." STOP=30 HOLD=5 STALL=45 v16b-menu.sh PAYLOAD.img   (QEMU copies; UFS applies to s5)
# The board's args (v9: ... hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150) become
#   s5: ... wfi=1 hakios-stall=45 hakios-stop-after=90 hakios-hold=15 hakios-idle=1 hakios-ufs=5  (S3: v15b + the super-tail write window)
#   s:  the same with hakios-ufs=4                                                                    (v15b read-only)
#   u:  the v14s probe (hakios-ufs=2)
#   w:  ... wfi=1 hakios-stall=45 hakios-stop-after=600 hakios-hold=15 hakios-idle=1                  (v12's long run)
# Then Restart / Power off. Only unixnu.toml changes.
set -euo pipefail
IMG=$1
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" "${EXTRA:-}" "${STOP:-90}" "${HOLD:-15}" "${STALL:-45}" "${UFS:-5}" <<'PY'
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
run = base.replace(' hakios-stop-after=150', f' hakios-stop-after={stop} hakios-hold={hold}') + ' hakios-idle=1'
s5_args = run + f' hakios-ufs={ufs}' + (' ' + extra if extra else '')
w_args = base.replace(' hakios-stop-after=150', f' hakios-stop-after=600 hakios-hold={hold}') + ' hakios-idle=1'
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
back = int(stop) + int(hold)
new = (entry('s5', f'HakiOS v16b (S3: v15b + write window = last 256 MiB of super, write/readback/negative tests, back to Android after ~{back} s)'
             + (f' [ufs={ufs} {extra}]' if (extra or ufs != "5") else ''), s5_args)
       + entry('s', f'HakiOS v15b (S2: Mt6897Ufs read-only, IOMedia + per-MiB verify, back to Android after ~{back} s)', run + ' hakios-ufs=4')
       + entry('u', 'HakiOS v14s (UFS init + S1 diagnostics + GPT probe, read-only)', run + ' hakios-ufs=2')
       + entry('w', 'HakiOS v12 (idle: WFI on, 10 min long run, back to Android after ~615 s)', w_args))
t = t[:m.start()] + new + t[m.end():]
dflt = os.environ.get('DEFAULT', 's5'); assert dflt in ('s5', 's', 'u', 'w'), dflt
t = t.replace('default = "xnu"', f'default = "{dflt}"')
assert f'default = "{dflt}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
