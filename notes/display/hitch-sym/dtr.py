import sys,re
for path in sys.argv[1:]:
    L=[l for l in open(path,errors='replace') if l.startswith('K-dtr: ') and re.match(r'K-dtr: \d+ ',l)]
    ev=[]
    for l in L:
        toks=l.split()[3:]
        for t in toks:
            m=re.match(r'([A-Z])(\d+)(?:#(\d+))?(?:/(\d+))?',t)
            if m: ev.append((m.group(1),int(m.group(2)),m.group(3),m.group(4)))
    t=0; frames={}; order=[]
    for k,d,g,x in ev:
        t+=d
        if g is None: continue
        g=int(g)
        if g not in frames: frames[g]={}; order.append(g)
        frames[g].setdefault(k,t)
    print('==',path,len(ev),'events, span %.1f ms'%(t/1000))
    prevA=None
    for g in order:
        f=frames[g]
        a=f.get('A'); c=f.get('C'); o=f.get('G') or f.get('D') or f.get('P')
        gap=(a-prevA)/1000 if (a is not None and prevA is not None) else 0
        flag=' <==' if gap>30 or (c and o and c-o>25000) else ''
        print('gen %4d A@%9.1fms  A-gap %6.1f  A->offer %6.1f  offer->end %6.1f%s'%(g,(a or 0)/1000,gap,((o-a)/1000 if o and a else -1),((c-o)/1000 if c and o else -1),flag))
        if a is not None: prevA=a
