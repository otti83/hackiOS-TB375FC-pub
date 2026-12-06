import sys,collections
ts=sorted(int(l.split()[0]) for l in open(sys.argv[1]) if len(l.split())>=6 and l.split()[0].isdigit())
t0,t1=float(sys.argv[2])*1e4,float(sys.argv[3])*1e4
ts=[t for t in ts if t0<=t<t1]
slots=[]
for t in ts:
    if not slots or t-slots[-1]>40: slots.append(t)   # same frame: draw + its copy within 4 ms
g=[(b-a)/10 for a,b in zip(slots,slots[1:]) if b-a<1000]
c=collections.Counter(min(int(x/16.67+0.5),4) for x in g)
print(sys.argv[2],"-",sys.argv[3],"s: frames",len(slots),"intervals by vsyncs",dict(sorted(c.items())),"mean %.1f ms"%(sum(g)/len(g)))
