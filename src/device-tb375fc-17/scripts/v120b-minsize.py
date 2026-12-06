#!/usr/bin/env python3
"""HakiOS v120b (own): the v120 pre-creation helpers compiled for size (the boot image's kernel field was 7,920 B over).
usage: v120b-minsize.py <metal-plugin dir>"""
import re, sys
from pathlib import Path
f = Path(sys.argv[1]) / 'frontend' / 'NativeBridgeMetalFrontend.mm'
s = f.read_text()
if '__attribute__((minsize)) static' not in s:
    a = s.index('// ---- HakiOS v120: render pipeline pre-creation')
    b = s.index('static bool renderDescriptor(MTLRenderPipelineDescriptor *d,NBRenderDescriptor *p,NSError **error) {', a)
    block, n = re.subn(r'(?m)^static ((?:bool|id|void|std::vector<std::string>) \*?hkPre\w+\()', r'__attribute__((minsize)) static \1', s[a:b])
    assert n >= 10, n
    s = s[:a] + block + s[b:]
    for name in ('static void hkPipeNote(', 'static void hkPipeDump() {', 'static void sampleConsoleDump() {'):
        assert s.count(name) == 1, name
        s = s.replace(name, '__attribute__((minsize)) ' + name)
    f.write_text(s)
print('v120b applied')
