import lzma, time, zlib
d = open('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img', 'rb').read()
g = zlib.compress(d, 9); l = lzma.compress(d, format=lzma.FORMAT_ALONE, preset=9 | lzma.PRESET_EXTREME)
for name, f in (('zlib inflate', lambda: zlib.decompress(g)), ('lzma decode (liblzma)', lambda: lzma.decompress(l, format=lzma.FORMAT_ALONE))):
    t = min((lambda s: (f(), time.perf_counter() - s)[1])(time.perf_counter()) for _ in range(3))
    print(f'{name}: {t * 1000:.0f} ms for 64 MiB')
