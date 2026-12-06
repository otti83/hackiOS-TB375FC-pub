#!/usr/bin/env python3
"""HakiOS v119 (own): the render pipeline journal (pipelines.log) only with the boot-arg mjournal=1.

The v118b sampler of the first frames of a gesture showed the render thread in the journal: every render pipeline and every function
specialization appended a line to <cache>/pipelines.log (fopen, fwrite, fclose on the creating thread) with QuartzCore's callers (backtrace,
dladdr of 24 frames, vm_read of the frame chain). It is a diagnostic (int-154/155); without mjournal=1 the frontend now leaves its path empty,
so journal() and journalRenderPipeline() return at once. The plugin passes mjournal=1 on as NATIVE_METAL_JOURNAL=1, in every process.

usage: v119-journal.py <metal-plugin dir>"""
import sys
from pathlib import Path


def rep(s, a, b, what):
    assert s.count(a) == 1, (what, s.count(a))
    return s.replace(a, b)


d = Path(sys.argv[1])
p = d / 'NativeMaliMetalPlugin.mm'
s = p.read_text()
if 'NATIVE_METAL_JOURNAL' not in s:
    s = rep(s, '''        {
            char sa[12];   // v117b: msamp=<s>, the render thread sampler's window
''', '''        {
            char mj[4];   // HakiOS v119: mjournal=1, the render pipeline journal (pipelines.log); off without it
            if (bootArgValue("mjournal", mj, sizeof mj) && mj[0] == '1')
                setenv("NATIVE_METAL_JOURNAL", "1", 1);
        }
        {
            char sa[12];   // v117b: msamp=<s>, the render thread sampler's window
''', 'plugin')
    p.write_text(s)
f = d / 'frontend' / 'NativeBridgeMetalFrontend.mm'
s = f.read_text()
if 'NATIVE_METAL_JOURNAL' not in s:
    s = rep(s, ''' if(cache){gJournalPath=std::string(cache)+"/pipelines.log";gJournalBegan=nowUs();}''',
            ''' // HakiOS v119: the journal (a line, with QuartzCore's callers, per pipeline and specialization, on the creating thread) only with mjournal=1.
 if(cache && getenv("NATIVE_METAL_JOURNAL")){gJournalPath=std::string(cache)+"/pipelines.log";gJournalBegan=nowUs();}''', 'frontend')
    f.write_text(s)
print('v119 applied')
