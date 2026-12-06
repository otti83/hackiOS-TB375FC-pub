import sys,bisect
L=[]
for line in open('/tmp/knm.txt'):
    p=line.split()
    if len(p)==3 and p[1] in 'tTsSdDbB':
        L.append((int(p[0],16),p[2]))
L.sort(); A=[a for a,_ in L]
def k(v):
    i=bisect.bisect_right(A,v)-1
    return '%s+%#x'%(L[i][1],v-L[i][0]) if i>=0 else '?'
if __name__=='__main__':
    for a in sys.argv[1:]: print(a,k(int(a,16)))
