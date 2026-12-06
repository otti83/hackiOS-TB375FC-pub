import uuid, sys
img = '/mnt/i/hakios-build/userdata/userdata-root.img'
u = uuid.UUID('04769D26-2CA0-4825-B443-E2E5F88300F2')
f = open(img, 'rb')
f.seek(1048576)
head = f.read(512 * 1024 * 1024)            # first 512 MiB of the OS window
print('OS window first sector:', head[512:520], 'NXSB at', head.find(b'NXSB'), 'APSB at', head.find(b'APSB'))
for name, pat in (('big-endian', u.bytes), ('little-endian', u.bytes_le)):
    print(name, 'offset in OS window:', head.find(pat))
