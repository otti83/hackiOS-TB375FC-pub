import sys, struct
sys.argv_saved=sys.argv; 
import importlib.util
spec=importlib.util.spec_from_file_location('dsx','/mnt/<workdir>/dsx.py')
dsx=importlib.util.module_from_spec(spec); spec.loader.exec_module(dsx)
from array import array
targets=[]
for t in sys.argv[1:]:
    targets.append(int(t,16) if t.startswith('0x') else [a for a,n in dsx.syms if n==t][0])
for a,s,o,m in dsx.files:
    if s<0x100000 or a>0x1a0000000: continue
    w=array('I'); w.frombytes(m[o:o+s//4*4])
    for t in targets:
        for i,v in enumerate(w):
            if (v&0xfc000000)==0x94000000 or (v&0xfc000000)==0x14000000:
                off=v&0x3ffffff
                if off&(1<<25): off-=1<<26
                pc=a+i*4
                if pc+off*4==t: print(hex(t),'<-',hex(pc),dsx.name(pc))
