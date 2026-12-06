import sys, struct, importlib.util
from array import array
spec=importlib.util.spec_from_file_location('dsx','/mnt/<workdir>/dsx.py')
dsx=importlib.util.module_from_spec(spec); spec.loader.exec_module(dsx)
lo,hi=int(sys.argv[1],16),int(sys.argv[2],16)
cf=set(int(x,16) for x in sys.argv[3:])
got=set()
for a,s,o,m in dsx.files:
    if s>0x40000000: continue
    w=array('Q'); w.frombytes(m[o:o+s//8*8])
    for i,v in enumerate(w):
        if (v&0xfffffffff) in cf: got.add(a+i*8)
print('slots',[hex(x) for x in sorted(got)][:20])
allt=cf|got
for a,s,o,m in dsx.files:
    if not (a<=lo<a+s): continue
    w=array('I'); w.frombytes(m[o+lo-a:o+hi-a])
    for i,v in enumerate(w):
        if (v&0x9f000000)!=0x90000000: continue
        imm=(((v>>5)&0x7ffff)<<2)|((v>>29)&3)
        if imm&(1<<20): imm-=1<<21
        pc=lo+i*4; page=(pc&~0xfff)+(imm<<12)
        for j in range(1,6):
            if i+j>=len(w): break
            u=w[i+j]
            if ((u>>5)&31)!=(v&31): continue
            if (u&0xffc00000)==0x91000000: t=page+((u>>10)&0xfff)
            elif (u&0xffc00000)==0xf9400000: t=page+((u>>10)&0xfff)*8
            else: continue
            if t in allt: print('ref',hex(pc),dsx.name(pc))
            break
