import sys,re,struct
f='/root/dsc2/dyld_shared_cache_arm64.17'
b=open(f,'rb').read()
mo,mc=struct.unpack_from('<II',b,0x10)
print([(hex(struct.unpack_from('<QQQ',b,mo+i*32)[0]),hex(struct.unpack_from('<QQQ',b,mo+i*32)[1])) for i in range(mc)])
for k in sys.argv[1:]:
    for m in re.finditer(re.escape(k.encode())+b'\x00',b):
        s=m.start()
        print('==',k,hex(s))
        seg=b[max(0,s-600):s+900]
        print([x.decode('latin1') for x in seg.split(b'\x00') if len(x)>2])
        break
