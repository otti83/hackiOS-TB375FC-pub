import struct
d='/root/dsc2/dyld_shared_cache_arm64.33.dylddata'
b=open(d,'rb').read()
mo,mc=struct.unpack_from('<II',b,0x10)
maps=[struct.unpack_from('<QQQII I',b,mo+i*32) for i in range(mc)]
print([(hex(m[0]),hex(m[1]),hex(m[2])) for m in maps])
va=0x1e90e0240
for a,s,o,*_ in maps:
    if a<=va<a+s: fo=o+va-a
print(hex(fo))
for i in range(6):
    print([hex(x) for x in struct.unpack_from('<QQQQ',b,fo+i*32)])
