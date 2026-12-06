#!/bin/bash
# Add HakiosEbs.efi to a built payload FAT (UniXNU-Build only) and load it from unixnu.toml:
#   add-ebs-to-payload.sh PAYLOAD.img HakiosEbs.efi
# The framework's payload step writes unixnu.toml without driver entries for loader = "firmware"; this inserts
#   driver  path = "Drivers/HakiosEbs.efi"  connect = false
# before the first entry (UniXNU resolves the path against \EFI\UniXNU, loads and starts it before the menu).
set -euo pipefail
IMG=$1
EFI=$2
W=$(mktemp -d)
mcopy -n -i "$IMG" ::/EFI/UniXNU/unixnu.toml "$W/unixnu.toml" < /dev/null
if grep -q 'HakiosEbs.efi' "$W/unixnu.toml"; then
  echo "already present"; rm -rf "$W"; exit 1
fi
python3 - "$W/unixnu.toml" <<'PY'
import sys
p = sys.argv[1]
t = open(p).read()
i = t.index('entry')
t = t[:i] + 'driver\npath = "Drivers/HakiosEbs.efi"\nconnect = false\n' + t[i:]
open(p, 'w').write(t)
PY
mmd -i "$IMG" ::/EFI/UniXNU/Drivers < /dev/null 2>/dev/null || true
mdel -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$W/unixnu.toml" ::/EFI/UniXNU/unixnu.toml < /dev/null
mcopy -i "$IMG" "$EFI" ::/EFI/UniXNU/Drivers/HakiosEbs.efi < /dev/null
echo "== unixnu.toml"; mtype -i "$IMG" ::/EFI/UniXNU/unixnu.toml < /dev/null
echo "== files"; mdir -i "$IMG" -/ ::/EFI < /dev/null | grep -v '^$' | head -30
fsck.fat -n "$IMG" | tail -2
rm -rf "$W"
