#!/bin/bash
# HakiOS v18 (UniXNU-Build; R3/R4): the owner root. Only unixnu.toml changes.
#   v18-menu.sh PAYLOAD.img                  (the device menu, default entry o)
#   DEFAULT=o|r|w UFS=7|6|0 EXTRA="..." STOP=300 HOLD=15 STALL=45 v18-menu.sh PAYLOAD.img   (QEMU copies; UFS applies to o)
# The board's args (... cpus=1 ... hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150; no rd=md0 since v18) become
#   o: ... wfi=1 hakios-stall=45 hakios-stop-after=300 hakios-hold=15 hakios-idle=1 hakios-ufs=7 hakios-root-unverified=1
#      data-persist=2 sheng-no-lc=1
#      The root is /chosen/root-matching (OS 04769D26-...): Mt6897Ufs publishes the SHNGROOT windows first; the OS and SystemOS
#      volumes authenticate by UUID only (R3 development stage); SystemOS is union-mounted over /, the Data seed (NativeRamBlock,
#      persistent store window at the end of `hakios`, the only writable range) goes on /private/var, then the IPSW's launchd.
#      sheng-no-lc=1: launch constraints off (zzyc-owner-skip-launch-constraints), as the reference boards.
#   r: v17's R2 diagnostics (hakios-ufs=6). With the v18 kernel and ADT the root is still chosen by UUID, and mode 6 never
#      authenticates a window, so this entry ends in "rootvp not authenticated after mounting" -> panic -> PSCI to Android after its
#      window logs. A real v17 fallback is the v17 image itself (loader-payload-boot_a-full-v17.bin).
#   w: the v12 long idle run with no storage driver (no root appears: ends with the root wait panic -> PSCI).
set -euo pipefail
IMG=$1
export MTOOLS_SKIP_CHECK=1
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/in.toml" < /dev/null
python3 - "$W/in.toml" "$W/out.toml" "${EXTRA:-}" "${STOP:-300}" "${HOLD:-15}" "${STALL:-45}" "${UFS:-7}" <<'PY'
import os, re, sys
src, dst, extra, stop, hold, stall, ufs = sys.argv[1:8]
t = open(src).read()
m = re.search(r'\[\[entry\]\]\nid = "xnu"\ntitle = "[^"]*"\ntype = "xnu"\npath = "([^"]+)"\ninitrd = "([^"]+)"\nargs = "([^"]+)"\n', t)
assert m, 'xnu entry not found'
path, initrd, args = m.groups()
assert 'hakios-ufs' not in args and 'rd=md0' not in args and 'hakios-hold' not in args and 'hakios-idle' not in args, args
assert ' hakios-panic-reset=0' in args and ' hakios-stop-after=150' in args and ' hakios-stall=45' in args, args
assert ' wfi=0' in args and ' cpus=1' in args, args
base = args.replace(' hakios-panic-reset=0', '').replace(' hakios-stall=45', f' hakios-stall={stall}').replace(' wfi=0', ' wfi=1')
run = lambda s: base.replace(' hakios-stop-after=150', f' hakios-stop-after={s} hakios-hold={hold}') + ' hakios-idle=1'
o_args = run(stop) + f' hakios-ufs={ufs} hakios-root-unverified=1 data-persist=2 sheng-no-lc=1' + (' ' + extra if extra else '')
assert len(o_args) < 1000, len(o_args)
entry = lambda i, title, a: (f'entry\nid = "{i}"\ntitle = "{title}"\ntype = "xnu"\npath = "{path}"\n'
                             f'initrd = "{initrd}"\nargs = "{a}"\n')
back = int(stop) + int(hold)
new = (entry('o', f'HakiOS v18 (R3/R4: iPadOS root from hakios by UUID, SystemOS union, persistent Data, IPSW launchd; back after ~{back} s)'
             + (f' [ufs={ufs} {extra}]' if (extra or ufs != "7") else ''), o_args)
       + entry('r', 'HakiOS v17 diagnostics on v18 (hakios-ufs=6: window logs, then the root is refused -> panic -> Android)', run(120) + ' hakios-ufs=6')
       + entry('w', 'HakiOS v12 idle run on v18 (no storage driver: ends with the root-wait panic -> Android)', run(120)))
t = t[:m.start()] + new + t[m.end():]
dflt = os.environ.get('DEFAULT', 'o'); assert dflt in ('o', 'r', 'w'), dflt
t = t.replace('default = "xnu"', f'default = "{dflt}"')
assert f'default = "{dflt}"' in t
open(dst, 'w').write(t)
PY
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/out.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n "$IMG" | tail -1
rm -rf "$W"
