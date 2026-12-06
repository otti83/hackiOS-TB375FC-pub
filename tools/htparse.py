#!/usr/bin/env python3
"""v91 hitch timeline (K-ht lines) -> per swipe: the longest frame gap after the lift and what SpringBoard's main thread and the cores did in it.

usage: python tools/htparse.py logs/stage2b-v91-run1/run-records.txt [-v]
Rows are 2 ms buckets from the swipe start. SB: P/E on a core, r runnable, w/u waiting, ? unknown. EV digit bits: 1 offer, 2 backboardd GPU
submit, 4 HID report. Cores: S SB main, s SB other, B backboardd, k kernel, o other task, . idle.
"""
import re
import sys
from collections import Counter

HINTS = {0: 'none', 1: 'kmutex', 2: 'port-recv', 3: 'portset-recv', 4: 'port-send', 5: 'port-send-transit', 6: 'semaphore',
         7: 'rw-read', 8: 'rw-write', 9: 'rw-upgrade', 10: 'user-lock', 11: 'pthread-mutex', 12: 'pthread-rw-read', 13: 'pthread-rw-write',
         14: 'pthread-cond', 15: 'parked-wq', 16: 'workloop-sync', 17: 'on-process', 18: 'sleep-inheritor', 19: 'eventlink-signal',
         20: 'eventlink-wait', 21: 'compressor', 22: 'parked-bound-wq', 23: 'page-busy', 24: 'pager-init', 25: 'pager-ready'}


def main():
    path = sys.argv[1]
    verbose = '-v' in sys.argv
    text = open(path, 'rb').read().decode('latin-1')
    heads, rows, others = {}, {}, {}
    for m in re.finditer(r'K-ht: swipe (\d+) start t=(\d+) ms lift \+(\d+) ms samples (\d+) attach (-?\d+) sb tid (\d+) \| window (\d+) ms: '
                         r'SB main on-core (\d+) us runnable\+running (\d+) us \| after lift (\d+) ms: on-core (\d+) us runnable\+running (\d+) us', text):
        k = int(m[1])
        heads[k] = dict(start=int(m[2]), lift=int(m[3]), samples=int(m[4]), attach=int(m[5]), tid=int(m[6]), win=int(m[7]), cpu=int(m[8]),
                        run=int(m[9]), alift=int(m[10]), acpu=int(m[11]), arun=int(m[12]))
    half = 245 if 'K-ht: 2 SB 490|' in text else 150   # v91w: 980 ms in two 245-bucket halves (lines over ~256 B lose their tail and newline)
    for m in re.finditer(r'K-ht: (\d+) (SB|HN|C\d|EV) (\d+)\|([^|\n]*?)(?=\||\n|K-ht: )', text):
        k, name, off, s = int(m[1]), m[2], int(m[3]), m[4][:half].ljust(half)
        rows.setdefault(k, {}).setdefault(name, {})[off] = s
    for m in re.finditer(r'K-ht: (\d+) others \(name:samples\)([^\n]*)', text):
        others[int(m[1])] = m[2].strip()
    for k in sorted(heads):
        h = heads[k]
        r = {n: ''.join(v[o] for o in sorted(v)) for n, v in rows.get(k, {}).items()}
        ev = r.get('EV', '')
        offers = [i * 2 for i, c in enumerate(ev) if c.isdigit() and int(c) & 1]
        lift = h['lift']
        print(f"== swipe {k} ({'next' if k % 2 == 0 else 'back'}) lift +{lift} ms, samples {h['samples']}, attach {h['attach']}, tid {h['tid']}")
        print(f"   SB main: window {h['win']} ms on-core {h['cpu'] / 1000:.1f} ms runnable+running {h['run'] / 1000:.1f} ms;"
              f" after lift ({h['alift']} ms): on-core {h['acpu'] / 1000:.1f} ms, runnable+running {h['arun'] / 1000:.1f} ms")
        gaps = [(b - a, a, b) for a, b in zip(offers, offers[1:])]
        after = [g for g in gaps if g[2] > lift]
        if not after:
            print('   no offers after the lift')
            continue
        g, a, b = max(after)
        print(f"   longest offer gap after lift: {g} ms (+{a} .. +{b}; lift+{a - lift} .. lift+{b - lift}); gaps >= 25 ms: "
              + ', '.join(f'{x[0]}@+{x[1]}' for x in gaps if x[0] >= 25))
        sb = r.get('SB', '')[a // 2:b // 2]
        hn = r.get('HN', '')[a // 2:b // 2]
        c = Counter(sb)
        tot = max(1, sum(c.values()))
        print('   SB main in the gap (2 ms buckets): ' + ', '.join(f'{x}:{n} ({100 * n // tot}%)' for x, n in c.most_common()))
        hc = Counter(ch for ch in hn if ch not in '. ')
        if hc:
            print('   wait hints in the gap: ' + ', '.join(f"{HINTS.get(ord(x) - 97, x)}:{n}" for x, n in hc.most_common()))
        busy = []
        for i in range(8):
            row = r.get(f'C{i}', '')[a // 2:b // 2]
            cc = Counter(row)
            busy.append(f"c{i} " + ''.join(f'{x}{n}' for x, n in cc.most_common() if x != ' '))
        print('   cores in the gap: ' + ' | '.join(busy))
        evg = ev[a // 2:b // 2]
        subs = [a + i * 2 for i, ch in enumerate(evg) if ch.isdigit() and int(ch) & 2]
        print(f"   bbd GPU submits in the gap at: {subs}")
        if k in others:
            print(f"   other tasks on cores (whole window): {others[k]}")
        if verbose:
            for n in ['EV', 'SB', 'HN'] + [f'C{i}' for i in range(8)]:
                print(f"   {n:2} {r.get(n, '')}")


if __name__ == '__main__':
    main()
