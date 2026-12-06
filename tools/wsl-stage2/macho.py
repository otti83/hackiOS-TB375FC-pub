import struct
f='/root/dsc2/dyld_shared_cache_arm64.17'
base=0x1b3874000
b=open(f,'rb').read()
o=0x1b616b000-base
magic,ct,cs,ft,nc,sz,fl,_=struct.unpack_from('<IiiIIIII',b,o)
p=o+32
for i in range(nc):
    cmd,cl=struct.unpack_from('<II',b,p)
    if cmd==0x19:
        name=b[p+8:p+24].split(b'\0')[0].decode()
        va,vs,fo,fs=struct.unpack_from('<QQQQ',b,p+24)
        ns=struct.unpack_from('<I',b,p+64)[0]
        print(name,hex(va),hex(vs))
        q=p+72
        for s in range(ns):
            sn=b[q:q+16].split(b'\0')[0].decode(); sa,ss=struct.unpack_from('<QQ',b,q+32)
            print('   ',sn,hex(sa),hex(ss)); q+=80
    p+=cl
