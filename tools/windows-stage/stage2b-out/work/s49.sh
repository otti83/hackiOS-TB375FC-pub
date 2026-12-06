cd /tmp
grep -c . lk.dis
grep -n -E "644d|0x5241|ARM" lk.dis | head
python3 - <<'PY'
d=open('/tmp/lk.bin','rb').read()
for s in [b'ARM\x64', b'ARMd', b'MZ', b'PE\0\0', b'image_size', b'text_offset', b'Image header', b'arm64']:
    print(s, [hex(i) for i in range(len(d)) if d.startswith(s,i)][:6])
PY
awk -F: '{a=strtonum("0x"$1)} a>=0x10000 && a<0x11300' lk.dis | grep -E "#0x3c\]|#0x38\]|#0x10\]|#0x8\]" | head -30
