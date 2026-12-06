# find code refs (adrp+add) to a CFString whose bytes are argv strings, across all dsc mappings of MobileInstallation range
import sys, struct, re, importlib.util
from array import array
spec=importlib.util.spec_from_file_location('dsx','/mnt/<workdir>/dsx.py')
dsx=importlib.util.module_from_spec(spec); spec.loader.exec_module(dsx)
lo,hi=int(sys.argv[1],16),int(sys.argv[2],16)
targets=set()
for a,s,o,m in dsx.files:
    for needle in sys.argv[3:]:
        for mm in re.finditer(b'\0'+re.escape(needle.encode())+b'\0', m[o:o+s]):
            sv=a+mm.start()+1; targets.add(sv)
# cfstrings: scan data mappings for pointers to targets at +16
cfs=set()
for a,s,o,m in dsx.files:
    if s>0x40000000: continue
    w=array('Q'); w.frombytes(m[o:o+s//8*8])
    for i,v in enumerate(w):
        if (v&0xfffffffff) in targets and i>=2: cfs.add(a+(i-2)*8)
allt=targets|cfs
print('strings',[hex(x) for x in targets],'cfstrings',[hex(x) for x in cfs])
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
            if (u&0xffc00000)==0x91000000 and ((u>>5)&31)==(v&31):
                t=page+((u>>10)&0xfff)
                if t in allt: print('ref',hex(pc),dsx.name(pc))
                break
