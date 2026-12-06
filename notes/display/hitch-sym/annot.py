import sys,re,os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import dsym, ksym
MACH=0x1cb780b58
def S(v,slide):
    if v>=0xfffffff000000000: return 'K:'+ksym.k(v)
    if v<0x180000000: return 'nonDSC'
    return dsym.sym(v-slide)
for path in sys.argv[1:]:
    lines=open(path,errors='replace').read().splitlines()
    slide=None
    for l in lines:
        m=re.search(r'hint 2/0 .* pc 0x([0-9a-f]+)',l)
        if 'K-freeze' in l and m and m.group(1).endswith('b58'):
            slide=int(m.group(1),16)-MACH; break
    print('#####',path,'slide',hex(slide) if slide is not None else None)
    if slide is None: continue
    for i,l in enumerate(lines):
        if not l.startswith('K-freeze'): continue
        if 'dump (' in l or 'task ' in l or 'dump done' in l:
            print(i+1, l); continue
        m=re.search(r'st (0x[0-9a-f]+) .*hint (\d+)/\d+ pri (\d+).* pc 0x([0-9a-f]+) lr 0x([0-9a-f]+)',l)
        if m:
            st,h,pri,pc,lr=m.groups()
            if st=='0x4' or os.environ.get('ALL'):
                print(i+1, l.split(' sp ')[0]); print('      pc', S(int(pc,16),slide)); print('      lr', S(int(lr,16),slide))
            continue
        m=re.match(r'K-freeze: cpu (\d+) irq pcs \(age us:pc\) (.*)',l)
        if m:
            print(i+1,'cpu',m.group(1))
            for t in m.group(2).split():
                age,pc=t.split(':'); v=int(pc,16)
                print('      %6s us  %s  %s'%(age,pc,S(v,slide)))
            continue
        print(i+1,l)
