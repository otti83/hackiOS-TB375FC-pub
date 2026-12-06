#!/bin/bash
# Edit the default m8g entry's args of a built payload: remove the tokens in $DEL, append $ADD. usage: DEL=.. ADD=.. setm8g.sh <payload dir>
set -eu
d=$1
export MTOOLS_SKIP_CHECK=1 DEL ADD
W=$(mktemp -d)
mcopy -n -i $d/payload.img ::/EFI/UniXNU/unixnu.toml $W/t < /dev/null
python3 - $W/t <<'PY'
import os, re, sys
p = sys.argv[1]; t = open(p).read()
m = re.search(r'(\[\[entry\]\]\nid = "m8g"\n(?:.*\n)*?args = ")([^"]+)(")', t)
args = ' ' + m.group(2) + ' '
for tok in os.environ.get('DEL', '').split():
    assert args.count(' ' + tok + ' ') == 1, tok
    args = args.replace(' ' + tok + ' ', ' ', 1)
args = args.strip() + os.environ.get('ADD', '')
assert len(args) < 1000, len(args)
t = t[:m.start(2)] + args + t[m.end(2):]
open(p, 'w').write(t)
print('m8g: -%s +%s: %d B' % (os.environ.get('DEL', '').strip(), os.environ.get('ADD', '').strip(), len(args)))
PY
mdel -i $d/payload.img ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i $d/payload.img $W/t ::/EFI/UniXNU/unixnu.toml < /dev/null
fsck.fat -n $d/payload.img | tail -1
mcopy -n -i $d/payload.img ::/EFI/UniXNU/unixnu.toml $d/unixnu.toml < /dev/null
rm -rf $W
