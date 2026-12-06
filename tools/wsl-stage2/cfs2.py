import sys,re
from array import array
f='/root/dsc2/dyld_shared_cache_arm64.17'
base=0x1b3874000
b=open(f,'rb').read()
q=array('Q'); q.frombytes(b[:len(b)//8*8])
n=sys.argv[1]
m=re.search(b'\x00'+re.escape(n.encode())+b'\x00',b)
a=base+m.start()+1
print(hex(a))
for i,v in enumerate(q):
    if (v&0xffffffff)==(a&0xffffffff) or (v&0xffffffff)==((a-0x180000000)&0xffffffff):
        print(hex(base+i*8),hex(v),[hex(x) for x in q[max(0,i-2):i+2]])
