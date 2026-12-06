#!/usr/bin/env python3
"""HakiOS v121b (own): room in the boot image's kernel field for v120/v121 (v121a: 14,656 B over). Empties the bodies of
diagnostics that the everyday args never run: QuartzCore caller lookup and the render pipeline journal line (both only with mjournal=1,
v119), the sampler's console profile (v117b, only with msamp=) and the v119c pipeline records; the sampler dump keeps the v120 K-pre line.
usage: v121b-trim.py <metal-plugin dir>"""
import sys
from pathlib import Path

def body(s, head, new):
    a = s.index(head)
    assert s.count(head) == 1, head
    i = s.index('{', a + len(head) - 1)
    depth = 0
    for j in range(i, len(s)):
        if s[j] == '{': depth += 1
        elif s[j] == '}':
            depth -= 1
            if depth == 0:
                return s[:i] + new + s[j + 1:]
    raise SystemExit('no end: ' + head)

f = Path(sys.argv[1]) / 'frontend' / 'NativeBridgeMetalFrontend.mm'
s = f.read_text()
if 'v121b: trimmed' not in s:
    s = body(s, 'static std::string quartzCoreCallers() {', '{return std::string();}   // v121b: trimmed (mjournal=1 only)')
    s = body(s, 'static void journalRenderPipeline(MTLRenderPipelineDescriptor *d,uint64_t began,const char *refused,const std::string &cost) {',
             '{(void)d;(void)began;(void)refused;(void)cost;}   // v121b: trimmed (mjournal=1 only)')
    s = body(s, '__attribute__((minsize)) static void hkPipeNote(char kind,uint64_t began,const char *name) {', '{(void)kind;(void)began;(void)name;}   // v121b: trimmed')
    s = body(s, '__attribute__((minsize)) static void hkPipeDump() {', '{hkPreStats();}   // v121b: trimmed')
    s = body(s, '__attribute__((minsize)) static void sampleConsoleDump() {', '{hkPipeDump();}   // v121b: trimmed')
    f.write_text(s)
print('v121b applied')
