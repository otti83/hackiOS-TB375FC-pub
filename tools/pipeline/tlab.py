import sys, collections
rows=[]
for l in open(sys.argv[1]):
    f=l.split()
    if len(f)<7 or f[6].count('.')<4 or '' in f[6].split('.'): continue
    try:
        t=int(f[0]); age,start,gpu,ctc=map(int,f[1:5]); rp=int(f[5].split('.')[0]); r=list(map(int,f[6].split('.')))
    except ValueError: continue
    rows.append((t,rp,gpu,ctc,r[0],r[1],r[2]))
rows.sort()
draw=[r for r in rows if r[1]>0]
print("draw CBs",len(draw),"t range",draw[0][0]/1e4,draw[-1][0]/1e4)
H={'ON':collections.Counter(),'off':collections.Counter()}; S={'ON':[], 'off':[]}
for a,b in zip(draw,draw[1:]):
    g=(b[0]-a[0])/10
    if g>100: continue
    st='ON' if (a[0]//40000)%2==1 else 'off'
    H[st][min(int(g/16.67+0.5),4)]+=1; S[st].append((g,a[6]/10,a[4]/10,a[2]/10))
import statistics as s
for k in H:
    v=S[k]
    if not v: continue
    tot=sum(H[k].values())
    print(k,"n",tot,"vsync multiples",dict(sorted(H[k].items())),"mean interval %.1f ms -> %.1f fps"%(s.mean([x[0] for x in v]),1000/s.mean([x[0] for x in v])),
      "sch med %.1f rep %.1f gpu %.1f"%(s.median([x[1] for x in v]),s.median([x[2] for x in v]),s.median([x[3] for x in v])))
