#!/usr/bin/env python3
"""HakiOS v41 (reviewer v40 review 2, item 4; notes/cpu/v41-build.md): the board copy drivers/GopFramebuffer = make-gopfb-v40.py
(UniXNU e47c1b8 + diagnostic hooks) + one change: a GPU completion that arrives when no offer is in flight (`!request`, e.g. after a
cancel and before the next offer) is counted as stale like one whose sequence does not match (before, it returned uncounted).
Usage: make-gopfb-v41.py <upstream GopFramebuffer dir (e47c1b8)> <board copy dir>
"""
import subprocess
import sys
from pathlib import Path

up, out = sys.argv[1], Path(sys.argv[2])
subprocess.run([sys.executable, str(Path(__file__).with_name('make-gopfb-v40.py')), up, str(out)], check=True)
p = out / 'NativeLegacyDisplay.cpp'
s = p.read_text()
a = '''        const OriginalLegacySwapRequest *request=gpuRequest;
        if(!request)return;
        // HakiOS v40 (review item 4): only the completion of the offer in flight ends it. After a cancel the presenter frees its slot before it
        // notifies, so an old notification can arrive after a new offer; it is counted and ignored (the new offer's own completion follows).
        if(sequence!=hkGpuSeq){hakios_gpu_stale_completions=hakios_gpu_stale_completions+1;return;}'''
assert s.count(a) == 1, 'anchor'
s = s.replace(a, '''        const OriginalLegacySwapRequest *request=gpuRequest;
        // HakiOS v40/v41 (review items 4): only the completion of the offer in flight ends it. After a cancel the presenter frees its slot
        // before it notifies, so an old notification can arrive with no offer in flight (v41: counted too) or after a new offer; either is
        // counted and ignored (the new offer's own completion follows).
        if(!request || sequence!=hkGpuSeq){hakios_gpu_stale_completions=hakios_gpu_stale_completions+1;return;}''')
p.write_text(s)
print('board copy v41 written:', out)
