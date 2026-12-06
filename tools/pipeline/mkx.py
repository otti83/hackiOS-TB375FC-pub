# mkx.py PREV NEW: payload-NEW/mk-NEW.sh from payload-PREV/mk-PREV.sh with the NEW addon (hk-addon-v96/NativeMaliMetal-NEW.addon) and trust
import re, hashlib, sys, os
prev, new = sys.argv[1], sys.argv[2]
H = '/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out'
NA = f'/root/stage2/hk-addon-v96/NativeMaliMetal-{new}.addon'
NS = hashlib.sha256(open(NA, 'rb').read()).hexdigest()
s = open(f'{H}/payload-{prev}/mk-{prev}.sh').read()
assert f'gpu-owner-trust-{prev}' in s
s = s.replace(f'gpu-owner-trust-{prev}', f'gpu-owner-trust-{new}').replace(f'payload-{prev}', f'payload-{new}')
s, n1 = re.subn(r'(?m)^ADDON=.*$', 'ADDON=' + NA, s)
s, n2 = re.subn(r'(?m)^echo "[0-9a-f]{64}  \$ADDON"', 'echo "' + NS + '  $ADDON"', s)
assert n1 == 1 and n2 == 1, (n1, n2)
os.makedirs(f'{H}/payload-{new}', exist_ok=True)
open(f'{H}/payload-{new}/mk-{new}.sh', 'w').write(s)
print('mk ok', NS)
