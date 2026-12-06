#!/usr/bin/env python3
r'''HakiOS v52 on top of v51 (4f83ce7): option D stage 2 = double buffering with an OVL flip (notes/display/option-d-plan.md, section 3),
plus per-frame timing lines. Boot-arg sheng-fb-flip=1 (needs sheng-fb-gpu=1); without it everything is v51.
1. package/LegacyDisplayProbe.cpp
   - hakios_flip_prepare(fbBase, fbBytes): maps OVL0 0x14402000 / OVL1 0x14602000, requires layer 0 only, L0_ADDR(OVL0) == fbBase,
     back buffer offset = L1_ADDR(OVL0) - L0_ADDR(OVL0) = L1_ADDR(OVL1) - L0_ADDR(OVL1), 4 KiB aligned, >= fbBytes, and
     offset + fbBytes <= 0x3e90000 (LK's framebuffer reservation, /reserved-memory framebuffer@fc16f000). Returns the offset or 0.
   - hakios_flip_show(index): writes L0_ADDR of both overlays (shadow registers; the OVL loads them at the next start of frame) and waits (<= 40 ms,
     busy 100 us steps) until both overlays are done with the old buffer. Ported from buntOS-TB375FC patch 0197 (mtk_ovl_layers_latched:
     FLOW_CTRL_DBG 0x240 FSM IDLE/WAIT_SOF, else EN bit20 READ_WORK_REG compare of SRC_CON and the layer addresses). Returns 0 latched, 1 not.
   - the presenter attach tries the two-buffer span first and falls back to the v51 single buffer; K-flip stats line in the K-disp2 shot.
2. drivers/GopFramebuffer/NativeGOPPresenter.cpp: scanout descriptor = both buffers (NGPMode.bytes = span); the GPU copy's destination is the
   buffer that is not shown (NGPSwap.reserved = its byte offset in the scanout, 0 = front; the plug-in patch FLIP_DEST uses it); on completion
   the overlays are flipped to it; any failure or abandon flips back to the LK front buffer and turns the flip off (the CPU copy then writes the
   shown buffer again). Per-frame K-flip lines (offer->hand, hand->done, flip) in the two unlock windows (htsyn..+14 s, +119..+134 s).
3. package/Tb375fcTouchDiag.cpp: K-fb samples the buffer that is shown.
4. scripts/v52-menu.sh: default m8g = v51 + " sheng-fb-flip=1".
Usage: v52-patch.py <device repo>'''
import sys
root = sys.argv[1]


def patch(path, edits):
    s = open(path).read()
    for a, b in edits:
        assert s.count(a) == 1, (path, a[:90])
        s = s.replace(a, b)
    open(path, 'w').write(s)


# ---- header
patch(root + '/drivers/GopFramebuffer/NativeGOPHandoff.h', [(
    'extern "C" void native_legacy_gpu_complete(void *display,int status,uint64_t sequence);',
    r'''extern "C" void native_legacy_gpu_complete(void *display,int status,uint64_t sequence);
// HakiOS v52 (sheng-fb-flip=1): the board package's OVL flip. prepare returns the byte offset of the second LK buffer (0: no flip), show writes both
// overlays' L0_ADDR to buffer 0 or 1 and returns 0 once both are done with the old buffer, 1 if not within 40 ms. hakios_flip_shown_off: the shown buffer.
extern "C" uint64_t hakios_flip_prepare(uint64_t fbBase,uint64_t fbBytes);
extern "C" int hakios_flip_show(int index);
extern "C" volatile uint64_t native_gop_flip_offset,native_gop_flip_stats[12],hakios_flip_shown_off;''')])

# ---- presenter
P = root + '/drivers/GopFramebuffer/NativeGOPPresenter.cpp'
patch(P, [
    ('volatile uint64_t native_gop_gpu_offers,native_gop_gpu_completions,native_gop_gpu_failures,native_gop_gpu_abandoned;',
     'volatile uint64_t native_gop_gpu_offers,native_gop_gpu_completions,native_gop_gpu_failures,native_gop_gpu_abandoned;\n'
     '/* v52: the second buffer\'s byte offset (set by the board package before start; 0 = single buffer) and statistics: [0] frames completed ok, [1] flips latched,\n'
     ' * [2] flips not latched in time, [3] flip us sum, [4] flip us max, [5] restores to the front buffer, [6] offer->done us sum, [7] offer->done us max, [8] lines logged, [9] on, [10] shown. */\n'
     'volatile uint64_t native_gop_flip_offset,native_gop_flip_stats[12];'),
    ('    bool online=false;\n    IOService *memorySource=nullptr;\n',
     '    bool online=false;\n    IOService *memorySource=nullptr;\n'
     '    bool flipOn=false;uint64_t flipOff=0;unsigned shown=0;uint64_t prevOffer=0;   // v52\n'),
    ('            uint64_t stride;uint32_t width,height,format;} swap={};',
     '            uint64_t stride;uint32_t width,height,format;uint32_t target;uint64_t tOffer,tHand;} swap={};'),
    ('    void abandonSwap();\npublic:',
     '    void abandonSwap();\n    void flipRestore();   // v52\npublic:'),
    ('       mapping->getLength()!=video.v_rowBytes*video.v_height)return false;',
     '       mapping->getLength()!=video.v_rowBytes*video.v_height+native_gop_flip_offset)return false;   // v52: the span of both buffers with the flip'),
    ('    online=true;native_gop_ready=1;if(gpuMode)gHandoff=this;registerService();return true;',
     '    if(gpuMode && native_gop_flip_offset) {flipOff=native_gop_flip_offset;flipOn=true;shown=0;hakios_flip_shown_off=0;native_gop_flip_stats[9]=1;}   // v52\n'
     '    online=true;native_gop_ready=1;if(gpuMode)gHandoff=this;registerService();return true;'),
    ('    if(gHandoff==this)gHandoff=nullptr;\n',
     '    if(gHandoff==this)gHandoff=nullptr;\n    flipRestore();   // v52: the LK front buffer is on screen again before the display driver goes back to its own copy\n'),
    ('        swap={true,false,++swapSequence,display,memory,nullptr,stride,width,height,format};\n',
     '        swap={true,false,++swapSequence,display,memory,nullptr,stride,width,height,format,0,0,0};\n        swap.tOffer=nowUs();   // v52\n'),
    ('    swap.map=map;\n    out->sequence=sequence;out->address=map->getVirtualAddress();out->bytes=map->getLength();out->stride=stride;\n    out->width=width;out->height=height;out->format=format;out->reserved=id;\n',
     '    swap.map=map;\n    swap.tHand=nowUs();swap.target=flipOn?(shown^1u):0;   // v52: the GPU writes the buffer that is not shown\n'
     '    out->sequence=sequence;out->address=map->getVirtualAddress();out->bytes=map->getLength();out->stride=stride;\n'
     '    out->width=width;out->height=height;out->format=format;out->reserved=flipOn?(swap.target?(uint32_t)flipOff:0u):0u;(void)id;\n'),
    ('''    auto done=swap;swap={};
    IOLockUnlock(gate);
    OSSafeReleaseNULL(done.map);done.memory->release();
    if(status)__atomic_fetch_add(&native_gop_gpu_failures,1,__ATOMIC_RELAXED);
    else native_gop_gpu_completions=native_gop_gpu_completions+1;
    native_legacy_gpu_complete(done.display,status,done.sequence);return kIOReturnSuccess;''',
     r'''    auto done=swap;swap={};
    IOLockUnlock(gate);
    OSSafeReleaseNULL(done.map);done.memory->release();
    // HakiOS v52: the GPU copy is done (the client waited for it). With the flip on, show the buffer it wrote (both overlays, shadow registers),
    // wait until the overlays are done with the old one, and only then tell the display driver (it releases the next frame at that point).
    const uint64_t tDone=nowUs();
    uint64_t tFlip=tDone;int flipResult=-1;
    if(flipOn) {
        if(status==0) {
            flipResult=hakios_flip_show((int)done.target);tFlip=nowUs();
            const uint64_t us=tFlip-tDone;
            if(flipResult==0) {
                shown=done.target;hakios_flip_shown_off=shown?flipOff:0;
                native_gop_flip_stats[1]=native_gop_flip_stats[1]+1;
            } else {
                native_gop_flip_stats[2]=native_gop_flip_stats[2]+1;
                IOLog("K-flip: the flip to buffer %u was not latched in 40 ms: back to the front buffer, flip off\n",done.target);
                flipRestore();
            }
            native_gop_flip_stats[3]=native_gop_flip_stats[3]+us;if(us>native_gop_flip_stats[4])native_gop_flip_stats[4]=us;
        } else flipRestore();
    }
    if(status==0) {
        native_gop_flip_stats[0]=native_gop_flip_stats[0]+1;
        const uint64_t total=tFlip-done.tOffer;native_gop_flip_stats[6]=native_gop_flip_stats[6]+total;
        if(total>native_gop_flip_stats[7])native_gop_flip_stats[7]=total;
        // per-frame lines in the two unlock windows (the synthetic swipe at htsyn s and again 120 s later): the real frame interval
        static unsigned synth=0xffffffffu;
        if(synth==0xffffffffu){synth=240;PE_parse_boot_argn("htsyn",&synth,sizeof synth);}
        const uint64_t sec=tDone/1000000;
        if(synth && ((sec+1>=synth && sec<synth+14) || (sec+1>=synth+120 && sec<synth+134)) && native_gop_flip_stats[8]<400) {
            native_gop_flip_stats[8]=native_gop_flip_stats[8]+1;
            IOLog("K-flip: t=%llu.%03llu seq %llu buf %u: offer->hand %llu hand->done %llu flip %llu us (%s) since-prev-offer %llu us\n",
                  tDone/1000000,(tDone/1000)%1000,done.sequence,flipOn?done.target:0u,done.tHand-done.tOffer,tDone-done.tHand,tFlip-tDone,
                  flipResult<0?"no flip":flipResult==0?"latched":"NOT latched",prevOffer?done.tOffer-prevOffer:0);
        }
        prevOffer=done.tOffer;
    }
    if(status)__atomic_fetch_add(&native_gop_gpu_failures,1,__ATOMIC_RELAXED);
    else native_gop_gpu_completions=native_gop_gpu_completions+1;
    native_legacy_gpu_complete(done.display,status,done.sequence);return kIOReturnSuccess;'''),
    ('void NativeGOPPresenter::abandonSwap() {\n    if(!gate)return;\n    dropKept();\n',
     r'''// HakiOS v52: the CPU copy (and the next boot stage) use the LK front buffer: put it back on screen and stop flipping.
void NativeGOPPresenter::flipRestore() {
    if(!flipOn)return;
    flipOn=false;native_gop_flip_stats[9]=0;
    if(shown) {
        if(hakios_flip_show(0)!=0)IOLog("K-flip: the restore of the front buffer was not latched in 40 ms\n");
        shown=0;native_gop_flip_stats[5]=native_gop_flip_stats[5]+1;
    }
    hakios_flip_shown_off=0;
}
void NativeGOPPresenter::abandonSwap() {
    if(!gate)return;
    flipRestore();
    dropKept();
'''),
])
# nowUs helper before the class
patch(P, [('class NativeGOPClient;\nclass NativeGOPPresenter;\n',
           'class NativeGOPClient;\nclass NativeGOPPresenter;\nstatic uint64_t nowUs() {uint64_t ns=0;absolutetime_to_nanoseconds(mach_absolute_time(),&ns);return ns/1000;}   // v52\n')])

# ---- package
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()
a = s.index('static void hakiosAttachGpuPresenter(')
b = s.index('OSSafeReleaseNULL(mem);\n}\n', a) + len('OSSafeReleaseNULL(mem);\n}\n')
new_attach = r'''// HakiOS v52: one attempt; flipOff != 0 makes the nub's range (and with it the presenter's scanout descriptor) span both LK buffers.
static bool hakiosAttachTry(const PE_Video &video, IOService *parent, uint64_t flipOff, const char **stepOut) {
    IOPlatformDevice *nub2 = new IOPlatformDevice;
    IODeviceMemory *mem = IODeviceMemory::withRange(video.v_baseAddr, video.v_rowBytes * video.v_height + flipOff);
    OSArray *ranges = OSArray::withCapacity(1);
    IOService *presenter = native_gop_presenter_create();
    bool a2 = false, s2 = false, pa = false, ok = false;
    const char *step = "alloc";
    native_gop_flip_offset = flipOff;
    if (nub2 && mem && ranges && parent && presenter && nub2->init()) {
        ranges->setObject(mem);
        nub2->setDeviceMemory(ranges);
        nub2->setName("NativeGOPHandoffFramebuffer");
        step = "nub attach";
        if ((a2 = nub2->attach(parent))) {
            step = "nub start";
            if ((s2 = nub2->start(parent))) {
                step = "presenter init";
                if (presenter->init()) {
                    step = "presenter attach";
                    if ((pa = presenter->attach(nub2))) {
                        native_gop_presenter_set_source(presenter, nub2);
                        step = "presenter start (mapping/mode check or gate)";
                        ok = presenter->start(nub2);
                    }
                }
            }
        }
    }
    *stepOut = step;
    if (ok) {gpuHandoffPresenter = presenter; return true;}
    if (pa) presenter->detach(nub2);
    if (s2) nub2->stop(parent);
    if (a2) nub2->detach(parent);
    OSSafeReleaseNULL(presenter);
    OSSafeReleaseNULL(nub2);
    OSSafeReleaseNULL(ranges);
    OSSafeReleaseNULL(mem);
    native_gop_flip_offset = 0;
    return false;
}
static void hakiosAttachGpuPresenter(const PE_Video &video, IOService *parent) {
    unsigned hkFlip = 0;
    PE_parse_boot_argn("sheng-fb-flip", &hkFlip, sizeof hkFlip);
    uint64_t off = hkFlip == 1 ? hakios_flip_prepare(video.v_baseAddr, (uint64_t)video.v_rowBytes * video.v_height) : 0;
    const char *step = "";
    if (off) {
        if (hakiosAttachTry(video, parent, off, &step)) {
            IOLog("TB375FC DISPLAY: GPU hand-off presenter attached with two LK buffers (flip offset %#llx)\n", off);
            return;
        }
        IOLog("TB375FC DISPLAY: two-buffer presenter NOT attached (step %s): trying the single buffer\n", step);
    }
    if (hakiosAttachTry(video, parent, 0, &step)) {
        IOLog("TB375FC DISPLAY: GPU hand-off presenter attached (sheng-fb-gpu=1)\n");
        return;
    }
    IOLog("TB375FC DISPLAY: GPU hand-off presenter NOT attached (step %s): the CPU copy stays\n", step);
}
'''
s = s[:a] + new_attach + s[b:]
# the statics gpuHandoffPresenter / hakiosAttach... come before NativeGOPHandoff.h is included? make sure the header is visible
assert s.index('#include "NativeGOPHandoff.h"') < s.index('static bool hakiosAttachTry(')
open(p, 'w').write(s)

patch(p, [
    ('    hakios_m4u_report(shot);   // v50\n',
     '    hakios_m4u_report(shot);   // v50\n    hakios_flip_line(shot);   // v52\n'),
    ('static void hakios_m4u_ovl(unsigned shot) {', r'''// ---- HakiOS v52: the OVL flip (ported from buntOS-TB375FC patch 0197 mtk_ovl_layers_latched / the two-pipe commit; registers: mtk_disp_ovl.c) ----
volatile uint64_t hakios_flip_shown_off;
static volatile uint32_t *flipOvl[2];
static uint32_t flipBase[2], flipOffset;
static const uint64_t flipPhys[2] = {0x14402000ULL, 0x14602000ULL};
enum {FLIP_EN = 0x00c, FLIP_SRC_CON = 0x02c, FLIP_L0_PITCH = 0x044, FLIP_FLOW = 0x240, FLIP_ADDR = 0xf40, FLIP_ADDR_STEP = 0x20};
// Whether the overlay is done with what its layers had before the last writes: between two frames (the next starts with the new layers) or the
// working copy already holds the new values (mtk_ovl_layers_latched). The only write here is EN's READ_WORK_REG bit, restored at once.
static bool flipLatched(volatile uint32_t *r) {
    const uint32_t state = r[FLIP_FLOW / 4] & 0x3ff;
    if (state == 0x1 || state == 0x2) return true;   // FSM IDLE or WAIT_SOF
    const uint32_t shadowSrc = r[FLIP_SRC_CON / 4];
    uint32_t shadow[4];
    for (unsigned i = 0; i < 4; i++) shadow[i] = r[(FLIP_ADDR + FLIP_ADDR_STEP * i) / 4];
    const uint32_t en = r[FLIP_EN / 4];
    r[FLIP_EN / 4] = en | (1u << 20);
    bool same = r[FLIP_SRC_CON / 4] == shadowSrc;
    for (unsigned i = 0; i < 4 && same; i++) same = r[(FLIP_ADDR + FLIP_ADDR_STEP * i) / 4] == shadow[i];
    r[FLIP_EN / 4] = en;
    return same;
}
extern "C" uint64_t hakios_flip_prepare(uint64_t fbBase, uint64_t fbBytes) {
    for (unsigned i = 0; i < 2; i++) {
        if (!flipOvl[i]) flipOvl[i] = (volatile uint32_t *)ml_io_map((vm_offset_t)flipPhys[i], 0x1000);
        if (!flipOvl[i]) {IOLog("K-flip: prepare: ml_io_map of OVL%u failed, no flip\n", i); return 0;}
    }
    volatile uint32_t *o0 = flipOvl[0], *o1 = flipOvl[1];
    const uint32_t a0 = o0[FLIP_ADDR / 4], a1 = o1[FLIP_ADDR / 4];
    const uint32_t b0 = o0[(FLIP_ADDR + FLIP_ADDR_STEP) / 4], b1 = o1[(FLIP_ADDR + FLIP_ADDR_STEP) / 4];
    const uint32_t s0 = o0[FLIP_SRC_CON / 4], s1 = o1[FLIP_SRC_CON / 4];
    const uint32_t p0 = o0[FLIP_L0_PITCH / 4], p1 = o1[FLIP_L0_PITCH / 4], q0 = o0[(FLIP_L0_PITCH + FLIP_ADDR_STEP) / 4], q1 = o1[(FLIP_L0_PITCH + FLIP_ADDR_STEP) / 4];
    const uint32_t off = b0 - a0;
    IOLog("K-flip: prepare: OVL0 L0_ADDR %08x L1_ADDR %08x SRC_CON %08x L0_PITCH %08x L1_PITCH %08x | OVL1 L0_ADDR %08x L1_ADDR %08x SRC_CON %08x L0_PITCH %08x L1_PITCH %08x | fb %#llx +%#llx, back buffer offset %#x\n",
          a0, b0, s0, p0, q0, a1, b1, s1, p1, q1, fbBase, fbBytes, off);
    // LK's framebuffer reservation is 0x3e90000 from the first buffer (/reserved-memory framebuffer@fc16f000); the back buffer must be a whole
    // second frame inside it, after the first, with layer 0 the only layer on and both overlays showing the same geometry.
    if (a0 != fbBase || (s0 & 0xf) != 1 || (s1 & 0xf) != 1 || p0 != p1 || b1 - a1 != off || (off & 0xfff) || off < fbBytes ||
        (uint64_t)off + fbBytes > 0x3e90000ULL || b0 < a0) {
        IOLog("K-flip: prepare: the overlays/back buffer are not as expected, no flip\n");
        return 0;
    }
    flipBase[0] = a0; flipBase[1] = a1; flipOffset = off;
    return off;
}
extern "C" int hakios_flip_show(int index) {
    if (!flipOvl[0] || !flipOvl[1] || !flipOffset) return 1;
    const uint32_t add = index ? flipOffset : 0;
    flipOvl[0][FLIP_ADDR / 4] = flipBase[0] + add;
    flipOvl[1][FLIP_ADDR / 4] = flipBase[1] + add;
    __asm__ volatile("dsb sy" ::: "memory");
    for (unsigned i = 0; i < 400; i++) {   // 40 ms, more than two frames
        if (flipLatched(flipOvl[0]) && flipLatched(flipOvl[1])) return 0;
        IODelay(100);
    }
    return 1;
}
extern "C" volatile uint64_t native_gop_flip_stats[12];
static void hakios_flip_line(unsigned shot) {
    const volatile uint64_t *f = native_gop_flip_stats;
    if (!f[0] && !f[9]) return;
    const uint64_t n = f[0], l = f[1];
    IOLog("K-flip: shot %u on %llu shown %llu frames %llu latched %llu not-latched %llu restores %llu flip mean %llu max %llu us offer->done mean %llu max %llu us lines %llu\n",
          shot, f[9], hakios_flip_shown_off ? 1ULL : 0ULL, n, l, f[2], f[5], l + f[2] ? f[3] / (l + f[2]) : 0, f[4], n ? f[6] / n : 0, f[7], f[8]);
}

static void hakios_m4u_ovl(unsigned shot) {'''),
])

# ---- touch diag: K-fb samples the shown buffer
patch(root + '/package/Tb375fcTouchDiag.cpp', [
    ('    auto fbpx = [&wc](uint32_t x, uint32_t y) -> uint32_t {\n        if (wc) return',
     '    auto fbpx = [&wc](uint32_t x, uint32_t y) -> uint32_t {\n'
     '        const uint64_t shownOff = hakios_flip_shown_off;   // v52: the flip shows the second LK buffer at times; its mapping is the presenter\'s (span)\n'
     '        if (shownOff && native_gop_virtual) return *(volatile uint32_t *)((uintptr_t)native_gop_virtual + (uintptr_t)shownOff + (uintptr_t)y * FB_STRIDE + 4 * (uintptr_t)x);\n'
     '        if (wc) return'),
    ('extern "C" volatile uintptr_t hakios_scanout_wc_va;\n',
     'extern "C" volatile uintptr_t hakios_scanout_wc_va;\nextern "C" volatile uint64_t hakios_flip_shown_off, native_gop_virtual;   // v52\n'),
])

# ---- menu
t = open(root + '/scripts/v51-menu.sh').read()
a = "'HakiOS v51 GPU COMPOSITING + GPU HAND-OFF PRESENTER (sheng-fb-gpu=1) ON 8 CPUs, 820 MHz, 300 s (back after ~315 s)'"
assert t.count(a) == 1
t = t.replace(a, "'HakiOS v52 GPU COMPOSITING + GPU HAND-OFF + DOUBLE BUFFER FLIP (sheng-fb-gpu=1 sheng-fb-flip=1) ON 8 CPUs, 820 MHz, 300 s (back after ~315 s)'")
b = "m8g_args = m8g_args + ' sheng-fb-gpu=1'   # v51: option D stage 1 (m8v keeps the v50 args)\n"
assert t.count(b) == 1
t = t.replace(b, b + "m8g_args = m8g_args + ' sheng-fb-flip=1'   # v52: option D stage 2\n")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v52: v51 menu, DEFAULT m8g + sheng-fb-flip=1 (double buffer, OVL flip); every other entry args-identical.\n', 1)
open(root + '/scripts/v52-menu.sh', 'w').write(t)
print('v52 patch applied')
