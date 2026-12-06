#!/usr/bin/env python3
"""HakiOS v40 (reviewer v39 round-2 review, items 1-4; notes/cpu/v40-build.md): the board copy drivers/GopFramebuffer = UniXNU
GopFramebuffer e47c1b8 with diagnostic hooks only (replaces make-gopfb-v39.py; the coordinator accepted the board copy in v39).
Built with --local-module driver:GopFramebuffer=<device repo>/drivers/GopFramebuffer.

Usage: make-gopfb-v40.py <upstream GopFramebuffer dir (e47c1b8)> <board copy dir>
Changes in NativeLegacyDisplay.cpp only (no behaviour change, nothing waits):
 1. Copy timing (K-disp): both ends read CNTVCT (as v39).
 2. Generations (package/LegacyDisplayProbe.cpp): validateSwap opens one; the offer returns the generation of the request it transfers;
    the driver keeps it for the completions that end later or elsewhere: hkLatchGen (direct flip, ended at its latch in latchTick),
    hkGpuGen (GPU copy, ended in finishGpuSwap: success = done; failure of a not-yet-retired swap = attempt failed, the CPU retry
    follows as its own path; failure of an early-retired swap = frame lost). The CPU copy and the blank fill end in the same kickOnce
    (native_legacy_transfer_observed). cancelSwapsAfterTimeout cancels every tracked generation and forgets the kept numbers.
 3. Time series (K-dtr): vsync timer entry (with the time to after the notification), validateSwap entry and verdict, transfer start.
"""
import re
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
    '// HakiOS v40 (make-gopfb-v40.py): diagnostic hooks of the board copy (package/LegacyDisplayProbe.cpp). Counting and time stamps only.\n'
    'extern "C" uint32_t native_legacy_swap_offer(uint32_t generation,const void *request,unsigned path);\n'
    'extern "C" void native_legacy_swap_end(uint32_t generation,unsigned how);\n'
    'extern "C" void native_legacy_swap_cancel(void);\n'
    'extern "C" uint64_t native_legacy_disp_ticks(void);\n'
    'extern "C" void native_legacy_disp_trace(unsigned type,uint64_t t0);\n'
    'extern "C" uint32_t native_legacy_disp_trace_req(unsigned type,const void *request);\n'
    'extern "C" uint32_t native_legacy_disp_validated(uint64_t t0,bool accepted,const void *request);\n'
    '// The generations of the direct flip and the GPU copy in flight, and the presenter sequence of the GPU offer in flight (one display;\n'
    '// file statics so the class layout stays e47c1b8\'s). hakios_gpu_stale_completions: GPU completions that named another offer (ignored).\n'
    'static uint32_t hkLatchGen,hkGpuGen;\n'
    'static uint64_t hkGpuSeq;\n'
    'extern "C" {volatile uint32_t hakios_gpu_stale_completions;}\n')
# 0. one declaration of the GPU hand-off relay (review item 7): NativeGOPHandoff.h, used here, by the presenter and by LegacyDisplayProbe.cpp
rep('extern "C" bool native_legacy_gpu_offer(void *display,IOMemoryDescriptor *,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);\n',
    '#include "NativeGOPHandoff.h"   // HakiOS v40: native_legacy_gpu_offer (returns the presenter sequence, 0 = refused), native_legacy_gpu_complete\n')
rep('''        if(!gpuBypass && native_legacy_gpu_offer(this,memory,sourceStride,width,height,half?halfOfferFormat():NGP_BGRX8888)) {''',
    '''        if(!gpuBypass && (hkGpuSeq=native_legacy_gpu_offer(this,memory,sourceStride,width,height,half?halfOfferFormat():NGP_BGRX8888))!=0) {''')
rep('''    void gpuComplete(int status) {
        struct Args {NativeLegacyDisplay *display;int status;} args={this,status};''', '''    void gpuComplete(int status,uint64_t sequence) {   // HakiOS v40: with the presenter sequence of the offer it completes
        struct Args {NativeLegacyDisplay *display;int status;uint64_t sequence;} args={this,status,sequence};''')
rep('a->display->finishGpuSwap(a->status);return kIOReturnSuccess;', 'a->display->finishGpuSwap(a->status,a->sequence);return kIOReturnSuccess;')
rep('if(loop)loop->runAction(action,this,&args);else finishGpuSwap(status);', 'if(loop)loop->runAction(action,this,&args);else finishGpuSwap(status,sequence);')
rep('''    void finishGpuSwap(int status) {
        const OriginalLegacySwapRequest *request=gpuRequest;
        if(!request)return;''', '''    void finishGpuSwap(int status,uint64_t sequence) {
        const OriginalLegacySwapRequest *request=gpuRequest;
        if(!request)return;
        // HakiOS v40 (review item 4): only the completion of the offer in flight ends it. After a cancel the presenter frees its slot before it
        // notifies, so an old notification can arrive after a new offer; it is counted and ignored (the new offer's own completion follows).
        if(sequence!=hkGpuSeq){hakios_gpu_stale_completions=hakios_gpu_stale_completions+1;return;}
        hkGpuSeq=0;''')
rep('extern "C" void native_legacy_gpu_complete(void *display,int status) {if(display)static_cast<NativeLegacyDisplay *>(display)->gpuComplete(status);}',
    'extern "C" void native_legacy_gpu_complete(void *display,int status,uint64_t sequence) {if(display)static_cast<NativeLegacyDisplay *>(display)->gpuComplete(status,sequence);}')
# 1. copy timing on CNTVCT
rep('__asm__ volatile("isb\\n\\tmrs %0, cntpct_el0":"=r"(copyStart));', '__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(copyStart));', 2)
rep('__asm__ volatile("isb\\n\\tmrs %0, cntpct_el0":"=r"(copyEnd));', '__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(copyEnd));', 2)
# 2. generations: where they are kept
rep('''        const OriginalLegacySwapRequest *request=latchRequest;latchRequest=nullptr;
        finishTransfer(request,true);''', '''        const OriginalLegacySwapRequest *request=latchRequest;latchRequest=nullptr;
        native_legacy_swap_end(hkLatchGen,0);hkLatchGen=0;   // HakiOS v40: the direct flip latched
        finishTransfer(request,true);''')
rep('''            if(slot>=0) {
                native_legacy_swap_stage(1);''', '''            if(slot>=0) {
                hkLatchGen=native_legacy_swap_offer(hkQGen,request,0);   // HakiOS v40: direct flip''')
rep('''            // The GPU writes the scanout memory behind the CPU's back: the differential copy's picture of it is stale from now on.
            native_legacy_swap_stage(1);''', '''            // The GPU writes the scanout memory behind the CPU's back: the differential copy's picture of it is stale from now on.
            hkGpuGen=native_legacy_swap_offer(hkQGen,request,1);   // HakiOS v40: GPU copy''')
rep('''        // Surfaces may be write-combined (iPadOS 27 display surfaces are): reading them uncached costs seconds per frame. Read through''',
    '''        native_legacy_swap_offer(hkQGen,request,2);   // HakiOS v40: the CPU copy (ended by native_legacy_transfer_observed)
        // Surfaces may be write-combined (iPadOS 27 display surfaces are): reading them uncached costs seconds per frame. Read through''')
rep('''            if(!native_legacy_prepare_scanout()) {native_legacy_transfer_observed(kIOReturnNotReady,request,0);return;}
            directToBoot();''', '''            if(!native_legacy_prepare_scanout()) {native_legacy_transfer_observed(kIOReturnNotReady,request,0);return;}
            native_legacy_swap_offer(hkQGen,request,3);   // HakiOS v40: blank fill (ended by native_legacy_transfer_observed)
            directToBoot();''')
rep('''        hkGpuSeq=0;
        gpuRequest=nullptr;
        if(gpuRetired) {''', '''        hkGpuSeq=0;
        gpuRequest=nullptr;
        const uint32_t hkGen=hkGpuGen;hkGpuGen=0;   // HakiOS v40
        if(gpuRetired) {
            native_legacy_swap_end(hkGen,status==0?0:2);   // HakiOS v40: done, or the early-retired frame is lost''')
rep('''        if(status==0) {
            native_legacy_transfer_observed(kIOReturnSuccess,request,gpuLength);
            finishTransfer(request,true);return;
        }
        native_legacy_gpu_fallback_observed(status);''', '''        native_legacy_swap_end(hkGen,status==0?0:1);   // HakiOS v40: done, or this attempt failed (the CPU retry follows)
        if(status==0) {
            native_legacy_transfer_observed(kIOReturnSuccess,request,gpuLength);
            finishTransfer(request,true);return;
        }
        native_legacy_gpu_fallback_observed(status);''')
rep('''        native_legacy_swap_timeouts=native_legacy_swap_timeouts+1;
''', '''        native_legacy_swap_timeouts=native_legacy_swap_timeouts+1;
        native_legacy_swap_cancel();hkLatchGen=0;hkGpuGen=0;hkGpuSeq=0;   // HakiOS v40: every tracked generation is cancelled
''')
# 3. the time series
rep('''        if(!request || !isValidated(request)){stat(4);return;}
''', '''        if(!request || !isValidated(request)){stat(4);return;}
        const uint32_t hkQGen=native_legacy_disp_trace_req('Q',request);   // HakiOS v40: transfer start; its generation goes to the offer
''')
rep('''        vsyncArmed=false;
        if(!vsyncTimer)return;''', '''        const uint64_t hkTick=native_legacy_disp_ticks();   // HakiOS v40: timer entry
        vsyncArmed=false;
        if(!vsyncTimer)return;''')
rep('''        native_legacy_vsync_observed(1,vsyncHz);
''', '''        native_legacy_vsync_observed(1,vsyncHz);
        native_legacy_disp_trace('T',hkTick);   // HakiOS v40: entry stamp, duration to after the notification
''')
rep('''        auto bytes=reinterpret_cast<const unsigned char *>(request);
        auto word=[&](unsigned offset){uint32_t value=0;memcpy(&value,bytes+offset,4);return value;};
        OSObject *surface=nullptr;unsigned reason=1;bool accepted=false;''', '''        const uint64_t hkSubmit=native_legacy_disp_ticks();   // HakiOS v40: the driver's first sight of the client's swap
        auto bytes=reinterpret_cast<const unsigned char *>(request);
        auto word=[&](unsigned offset){uint32_t value=0;memcpy(&value,bytes+offset,4);return value;};
        OSObject *surface=nullptr;unsigned reason=1;bool accepted=false;''')
rep('''        native_legacy_swap_validation_observed(accepted,reason,request,surface);return accepted;''',
    '''        native_legacy_disp_validated(hkSubmit,accepted,request);   // HakiOS v40: opens a generation when accepted
        native_legacy_swap_validation_observed(accepted,reason,request,surface);return accepted;''')
assert 'native_legacy_swap_stage(1)' not in s and 'cntpct' not in s
assert not re.search(r'__asm__ volatile\s*\(\s*"[^"]*;[^"]*"', s)   # no ';' inside asm strings (a comment for this assembler)
p.write_text(s)

# The presenter: one shared declaration, the offer returns its sequence, completions and abandons pass it on (review items 4 and 7).
(out / 'NativeGOPHandoff.h').write_text('''// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS v40 (make-gopfb-v40.py): the one declaration of the GPU hand-off relay between the display driver (NativeLegacyDisplay.cpp),
// the presenter (NativeGOPPresenter.cpp) and the board's relay (package/LegacyDisplayProbe.cpp). Before, the relay declared and defined
// native_gop_gpu_offer without the format argument the other two pass, so the presenter received whatever was in that register.
#pragma once
#include <stdint.h>
class IOService;
class IOMemoryDescriptor;
// Returns the presenter's sequence number of the accepted offer, 0 if refused.
extern "C" uint64_t native_legacy_gpu_offer(void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);
extern "C" uint64_t native_gop_gpu_offer(IOService *presenter,void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);
// Provided by the display driver: finishes (status 0) or fails the offer with this sequence.
extern "C" void native_legacy_gpu_complete(void *display,int status,uint64_t sequence);
''')
q = out / 'NativeGOPPresenter.cpp'
s = q.read_text()
rep('#include "NativeGOPWire.h"\n', '#include "NativeGOPWire.h"\n#include "NativeGOPHandoff.h"   // HakiOS v40\n')
rep('bool native_gop_gpu_offer(IOService *,void *display,IOMemoryDescriptor *,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);\n', '')
rep('''// Provided by the display driver: finishes (status 0) or fails the swap that was offered.
void native_legacy_gpu_complete(void *display,int status);
''', '')
rep('    bool offer(void *display,IOMemoryDescriptor *,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);',
    '    uint64_t offer(void *display,IOMemoryDescriptor *,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);   // HakiOS v40: sequence or 0')
rep('bool NativeGOPPresenter::offer(void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format) {',
    'uint64_t NativeGOPPresenter::offer(void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format) {')
rep('    if(!gpuMode || !memory || !display || !gate)return false;', '    if(!gpuMode || !memory || !display || !gate)return 0;')
rep('    IOLockUnlock(gate);return accepted;', '    const uint64_t sequence=accepted?swap.sequence:0;   // HakiOS v40\n    IOLockUnlock(gate);return sequence;')
rep('    native_legacy_gpu_complete(done.display,status);return kIOReturnSuccess;', '    native_legacy_gpu_complete(done.display,status,done.sequence);return kIOReturnSuccess;')
rep('    native_legacy_gpu_complete(done.display,kIOReturnAborted);', '    native_legacy_gpu_complete(done.display,kIOReturnAborted,done.sequence);')
rep('''extern "C" bool native_gop_gpu_offer(IOService *presenter,void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format) {
    NativeGOPPresenter *p=OSDynamicCast(NativeGOPPresenter,presenter);
    return p && p->offer(display,memory,stride,width,height,format);''', '''extern "C" uint64_t native_gop_gpu_offer(IOService *presenter,void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format) {
    NativeGOPPresenter *p=OSDynamicCast(NativeGOPPresenter,presenter);
    return p ? p->offer(display,memory,stride,width,height,format) : 0;''')
assert not re.search(r'__asm__ volatile\s*\(\s*"[^"]*;[^"]*"', s)
q.write_text(s)
print('presenter written')
print('board copy written:', out)
