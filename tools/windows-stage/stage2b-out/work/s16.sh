cd ~/hakios/device-backup/full
xxd -l 0x240 lk_a.bin | head -40
python3 - <<'PY'
d=open('/home/<user>/hakios/device-backup/full/lk_a.bin','rb').read()
import struct
i=0
while True:
    i=d.find(b'\x88\x16\x88\x58',i)
    if i<0: break
    sz=struct.unpack_from('<I',d,i+4)[0]; name=d[i+8:i+40].split(b'\0')[0]; addr=struct.unpack_from('<I',d,i+40)[0]
    hs=struct.unpack_from('<I',d,i+48)[0] if True else 0
    print(hex(i),hex(sz),name,hex(addr), 'hdrsize?',hex(struct.unpack_from('<I',d,i+52)[0]))
    i+=4
for s in [b'decompress kernel image fail!!!', b'kernel_load_addr=0x%08lx, zimage_size=0x%08x', b'gzip decompress failure', b'decompress kernel image...', b'kernel_addr (0x%p) is not taken from mb']:
    print(s, [hex(j) for j in range(len(d)) if d.startswith(s,j)][:4])
PY
