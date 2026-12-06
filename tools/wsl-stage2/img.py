import struct
b=open('/root/dsc/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64','rb').read()
io,ic=struct.unpack_from('<II',b,0x1c0)
for i in range(ic):
    addr,mt,ino,pth,pad=struct.unpack_from('<QQQII',b,io+i*32)
    p=b[pth:b.index(b'\0',pth)].decode()
    if any(k in p for k in ('CoreBrightness','CoreFoundation.framework','IOMobileFramebuffer','BackBoardServices','/IOKit.framework/Versions/A/IOKit')) : print(hex(addr),p)
