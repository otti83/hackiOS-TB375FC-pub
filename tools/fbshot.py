"""Render the v23x+ "K-fb:" framebuffer thumbnails from a run log into PNG files (and an 8x-scaled copy).

Usage: python tools/fbshot.py <run-records.txt> <out-dir>
Each pixel is three hex nibbles taken from bits 23:20, 15:12, 7:4 of the 32-bit GOP pixel (BGRX: R, G, B).
"""
import re, sys, os, zlib, struct

def png(path, w, h, rows):
    raw = b''.join(b'\x00' + bytes(r) for r in rows)
    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))

def main(log, out):
    os.makedirs(out, exist_ok=True)
    shots = {}
    meta = {}
    for line in open(log, errors='replace'):
        m = re.search(r'K-fb: s(\d+) r(\d+)([ab]) ([0-9a-f]+)', line)
        if m:
            s, r, half, data = int(m[1]), int(m[2]), m[3], m[4]
            shots.setdefault(s, {})[(r, half)] = data
            continue
        m = re.search(r'K-fb: shot (\d+) t=(\d+) ms \(synth ([+-]\d+) s\)', line)
        if m:
            meta[int(m[1])] = (int(m[2]), m[3])
    for s, parts in sorted(shots.items()):
        rows_n = max(r for r, _ in parts) + 1
        rows, scaled = [], []
        for r in range(rows_n):
            d = parts.get((r, 'a'), '0' * 144) + parts.get((r, 'b'), '0' * 144)
            px = []
            for i in range(0, len(d) - 2, 3):
                px += [int(d[i], 16) * 17, int(d[i + 1], 16) * 17, int(d[i + 2], 16) * 17]
            rows.append(px)
            big = []
            for i in range(0, len(px), 3):
                big += px[i:i + 3] * 8
            scaled += [big] * 8
        w = len(rows[0]) // 3
        t, off = meta.get(s, (0, '?'))
        name = f'shot{s}-t{t // 1000}s-synth{off}'.replace('?', 'unknown')   # '?' is not allowed in Windows file names
        png(os.path.join(out, name + '.png'), w, rows_n, rows)
        png(os.path.join(out, name + '-x8.png'), w * 8, rows_n * 8, scaled)
        missing = sum(1 for r in range(rows_n) for h in 'ab' if (r, h) not in parts)
        print(f'{name}: {w}x{rows_n}, missing half-rows {missing}')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
