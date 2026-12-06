#!/usr/bin/env python3
"""HakiOS v39 (review fix, reviewer items 1, 2, 4): the board copy drivers/GopFramebuffer = UniXNU GopFramebuffer e47c1b8 with
diagnostic hooks only (notes/cpu/v39-build.md). Built with --local-module driver:GopFramebuffer=<device repo>/drivers/GopFramebuffer.

Usage: make-gopfb-v39.py <upstream GopFramebuffer dir (e47c1b8)> <board copy dir>
Changes in NativeLegacyDisplay.cpp (nothing else; no behaviour change, no wait):
 1. Copy timing (K-disp "copies ... us"): both ends read CNTVCT instead of CNTPCT (CNTPCT read at EL1 jumps on this board).
 2. The swap-stage hooks carry the request: native_legacy_swap_stage(1) -> native_legacy_swap_mark(1, request, path) on the direct flip
    and GPU paths, plus the same mark where the CPU copy (and the blank fill) is chosen, which had none (offer->copy-end was 0 there).
    cancelSwapsAfterTimeout marks the tracked swaps cancelled.
 3. One time series (K-dtr, LegacyDisplayProbe.cpp) for the unlock window: vsync timer entry (with the time to after the notification),
    validateSwap entry (the first point where the driver sees the client's swap) with its verdict, transfer start (kickOnce took a
    validated request), the chosen path, the copy end.
"""
import shutil
import sys
from pathlib import Path

up, out = Path(sys.argv[1]), Path(sys.argv[2])
if out.exists():
    shutil.rmtree(out)
shutil.copytree(up, out, ignore=shutil.ignore_patterns('.git'))
p = out / 'NativeLegacyDisplay.cpp'
s = p.read_text()


def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (s.count(a), a[:120])
    s = s.replace(a, b)


rep('extern "C" void native_legacy_swap_stage(unsigned);\n',
    'extern "C" void native_legacy_swap_stage(unsigned);\n'
    '// HakiOS v39 (make-gopfb-v39.py): diagnostic hooks of the board copy (package/LegacyDisplayProbe.cpp). Counting and time stamps only.\n'
    'extern "C" void native_legacy_swap_mark(unsigned stage,const void *request,unsigned path);\n'
    'extern "C" uint64_t native_legacy_disp_ticks(void);\n'
    'extern "C" void native_legacy_disp_trace(unsigned type,uint64_t t0);\n'
    'extern "C" void native_legacy_disp_validated(uint64_t t0,bool accepted,const void *request);\n')
# 1. copy timing on CNTVCT
rep('__asm__ volatile("isb\\n\\tmrs %0, cntpct_el0":"=r"(copyStart));', '__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(copyStart));', 2)
rep('__asm__ volatile("isb\\n\\tmrs %0, cntpct_el0":"=r"(copyEnd));', '__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(copyEnd));', 2)
# 2. swap marks with the request
rep('''            if(slot>=0) {
                native_legacy_swap_stage(1);''', '''            if(slot>=0) {
                native_legacy_swap_mark(1,request,0);   // HakiOS v39: direct flip''')
rep('''            // The GPU writes the scanout memory behind the CPU's back: the differential copy's picture of it is stale from now on.
            native_legacy_swap_stage(1);''', '''            // The GPU writes the scanout memory behind the CPU's back: the differential copy's picture of it is stale from now on.
            native_legacy_swap_mark(1,request,1);   // HakiOS v39: GPU copy''')
rep('''        // Surfaces may be write-combined (iPadOS 27 display surfaces are): reading them uncached costs seconds per frame. Read through''',
    '''        native_legacy_swap_mark(1,request,2);   // HakiOS v39: the CPU copy is chosen
        // Surfaces may be write-combined (iPadOS 27 display surfaces are): reading them uncached costs seconds per frame. Read through''')
rep('''            if(!native_legacy_prepare_scanout()) {native_legacy_transfer_observed(kIOReturnNotReady,request,0);return;}
            directToBoot();''', '''            if(!native_legacy_prepare_scanout()) {native_legacy_transfer_observed(kIOReturnNotReady,request,0);return;}
            native_legacy_swap_mark(1,request,3);   // HakiOS v39: blank fill
            directToBoot();''')
rep('''        native_legacy_swap_timeouts=native_legacy_swap_timeouts+1;
''', '''        native_legacy_swap_timeouts=native_legacy_swap_timeouts+1;
        native_legacy_swap_mark(3,nullptr,0);   // HakiOS v39: the tracked swaps are cancelled
''')
# 3. the time series
rep('''        if(!request || !isValidated(request)){stat(4);return;}
''', '''        if(!request || !isValidated(request)){stat(4);return;}
        native_legacy_disp_trace('Q',native_legacy_disp_ticks());   // HakiOS v39: transfer start
''')
rep('''        vsyncArmed=false;
        if(!vsyncTimer)return;''', '''        const uint64_t hkTick=native_legacy_disp_ticks();   // HakiOS v39: timer entry
        vsyncArmed=false;
        if(!vsyncTimer)return;''')
rep('''        native_legacy_vsync_observed(1,vsyncHz);
''', '''        native_legacy_vsync_observed(1,vsyncHz);
        native_legacy_disp_trace('T',hkTick);   // HakiOS v39: entry stamp, duration to after the notification
''')
rep('''        auto bytes=reinterpret_cast<const unsigned char *>(request);
        auto word=[&](unsigned offset){uint32_t value=0;memcpy(&value,bytes+offset,4);return value;};
        OSObject *surface=nullptr;unsigned reason=1;bool accepted=false;''', '''        const uint64_t hkSubmit=native_legacy_disp_ticks();   // HakiOS v39: the client's swap reaches the driver
        auto bytes=reinterpret_cast<const unsigned char *>(request);
        auto word=[&](unsigned offset){uint32_t value=0;memcpy(&value,bytes+offset,4);return value;};
        OSObject *surface=nullptr;unsigned reason=1;bool accepted=false;''')
rep('''        native_legacy_swap_validation_observed(accepted,reason,request,surface);return accepted;''',
    '''        native_legacy_disp_validated(hkSubmit,accepted,request);   // HakiOS v39
        native_legacy_swap_validation_observed(accepted,reason,request,surface);return accepted;''')
assert 'native_legacy_swap_stage(1)' not in s and 'cntpct' not in s
p.write_text(s)
print('board copy written:', out)
