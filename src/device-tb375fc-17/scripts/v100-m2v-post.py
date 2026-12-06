#!/usr/bin/env python3
# HakiOS v100: after v79/v81 on a 963f0e64 tree. The driver's deviations are a set there, not a map of standings, and two of the names v81
# accepts are gone (unused here: mpl bit 512 claims the half arithmetic, fma and conversion only).
import sys

p = sys.argv[1] + '/crates/metal2vulkan/src/device/derive.rs'
s = open(p).read()
a = 'deviations.entry(d).or_insert(Standing::Measured);'
assert s.count(a) == 1
s = s.replace(a, 'deviations.insert(d);   // HakiOS v100: a set on 963f0e64')
for gone in ('                    "MetalHalfQuantize" => DriverDeviation::MetalHalfQuantize,\n',
             '                    "MetalHalfColorNans" => DriverDeviation::MetalHalfColorNans,\n',
             '                    "HalfColorOutputBits" => DriverDeviation::HalfColorOutputBits,\n'):
    assert s.count(gone) == 1, gone
    s = s.replace(gone, '')
open(p, 'w').write(s)
print('v81 on 963f0e64: deviations.insert, two names gone')
