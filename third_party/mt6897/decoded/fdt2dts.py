import sys,struct
def be32(b,o): return struct.unpack_from('>I',b,o)[0]
def extract_dtbs(data):
    if be32(data,0)==0xd7b7ab1e:
        hs,ts,es,n,eo=struct.unpack_from('>5I',data,8)[0:5]
        # header: magic,total,header_size,entry_size,count,entries_offset,page,version
        magic,total,hsz,esz,cnt,eoff,page,ver=struct.unpack_from('>8I',data,0)
        out=[]
        for i in range(cnt):
            dsz,doff,i_id,rev,c0,c1,c2,c3=struct.unpack_from('>8I',data,eoff+i*esz)
            out.append((f'id={i_id:#x} rev={rev:#x} custom={c0:#x},{c1:#x},{c2:#x},{c3:#x}',data[doff:doff+dsz]))
        return out
    res=[];o=0
    while True:
        o=data.find(b'\xd0\x0d\xfe\xed',o)
        if o<0: break
        ts=be32(data,o+4); res.append((f'off={o:#x}',data[o:o+ts])); o+=ts
    return res
def isstr(v):
    if not v or v[-1]!=0: return False
    for s in v[:-1].split(b'\0'):
        if not s: return False
        if any((c<32 and c not in (9,10)) or c>126 for c in s): return False
    return True
def fmt(v):
    if len(v)==0: return ''
    if isstr(v): return ' = '+', '.join('"%s"'%s.decode() for s in v[:-1].split(b'\0'))
    if len(v)%4==0: return ' = <'+' '.join('0x%x'%be32(v,i) for i in range(0,len(v),4))+'>'
    return ' = ['+' '.join('%02x'%c for c in v)+']'
def dump(b,f):
    magic,tot,offs,offstr,offrsv,ver=struct.unpack_from('>6I',b,0)
    f.write(f'/* version {ver} */\n')
    o=offrsv
    while True:
        a,s=struct.unpack_from('>QQ',b,o); o+=16
        if a==0 and s==0: break
        f.write(f'/memreserve/ {a:#x} {s:#x};\n')
    o=offs; d=0
    def st(n): e=b.index(b'\0',offstr+n); return b[offstr+n:e].decode()
    while True:
        t=be32(b,o); o+=4
        if t==1:
            e=b.index(b'\0',o); name=b[o:e].decode() or '/'; o=(e+4)&~3
            f.write('\t'*d+name+' {\n'); d+=1
        elif t==2: d-=1; f.write('\t'*d+'};\n')
        elif t==3:
            l,n=struct.unpack_from('>II',b,o); o+=8; v=b[o:o+l]; o=(o+l+3)&~3
            f.write('\t'*d+st(n)+fmt(v)+';\n')
        elif t==4: pass
        elif t==9: break
for path,outp in zip(sys.argv[1::2],sys.argv[2::2]):
    data=open(path,'rb').read()
    for i,(tag,b) in enumerate(extract_dtbs(data)):
        with open(f'{outp}.{i}.dts','w') as f:
            f.write(f'/* {path} entry {i} {tag} */\n'); dump(b,f)
        print(outp,i,tag,len(b))
