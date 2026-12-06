#!/usr/bin/env python3
r'''HakiOS v51 on top of v50 (0c42344): option D stage 1 (notes/display/option-d-plan.md) + K-m4u power-check fix.
1. package/LegacyDisplayProbe.cpp: on the phase-4 display path with boot-arg sheng-fb-gpu=1, create a SECOND platform nub that carries the
   framebuffer range (attached to the resource service, away from the display subsystem), create NativeGOPPresenter on it
   (native_gop_presenter_set_source + start; the presenter's GPU mode sets gHandoff) and set gpuHandoffPresenter (never set before on this board:
   v50d's "no GPU hand-off in the display driver"). Each step is logged: "TB375FC DISPLAY: GPU hand-off presenter attached" or
   "... NOT attached (step X)". Failure leaves the CPU copy path as before.
2. K-m4u: v50 showed power voter 0x10321410 = 0x80000000 with the display running, so the 0x80000079 test was wrong. Now the raw voter is logged
   only, the OVL registers (proven readable in v49) are always read, and larb / IOMMU / SMI reads are skipped (no per-block clock/power
   status can be checked) unless boot-arg hm4u=1 (not in any menu entry). Read-only.
3. scripts/v51-menu.sh: default m8g = v50 args + " sheng-fb-gpu=1" (m8v unchanged).
Usage: v51-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()
def rep(a, b):
    global s
    assert s.count(a) == 1, a[:80]
    s = s.replace(a, b)

rep('static IOService *activeLegacyDisplay;\n', r'''static IOService *activeLegacyDisplay;
// HakiOS v51 (option D stage 1): the GPU hand-off presenter next to the display driver. NativeGOPPresenter was only ever created in the
// display-less phase 3; with the display driver (phase 4) nothing set gpuHandoffPresenter, so every offer was refused. The presenter gets
// its own nub (same framebuffer range) attached to the resource service, away from the display subsystem's node.
static void hakiosAttachGpuPresenter(const PE_Video &video, IOService *parent) {
    IOPlatformDevice *nub2 = new IOPlatformDevice;
    IODeviceMemory *mem = IODeviceMemory::withRange(video.v_baseAddr, video.v_rowBytes * video.v_height);
    OSArray *ranges = OSArray::withCapacity(1);
    IOService *presenter = native_gop_presenter_create();
    bool a2 = false, s2 = false, pa = false, ok = false;
    const char *step = "alloc";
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
    if (ok) {
        gpuHandoffPresenter = presenter;
        IOLog("TB375FC DISPLAY: GPU hand-off presenter attached (sheng-fb-gpu=1)\n");
        return;
    }
    IOLog("TB375FC DISPLAY: GPU hand-off presenter NOT attached (step %s): the CPU copy stays\n", step);
    if (pa) presenter->detach(nub2);
    if (s2) nub2->stop(parent);
    if (a2) nub2->detach(parent);
    OSSafeReleaseNULL(presenter);
    OSSafeReleaseNULL(nub2);
    OSSafeReleaseNULL(ranges);
    OSSafeReleaseNULL(mem);
}
''')

rep('''                    if (started && phase == 4) {
                        activeLegacyDisplay = display;''', '''                    if (started && phase == 4) {
                        {unsigned hkGpu = 0; PE_parse_boot_argn("sheng-fb-gpu", &hkGpu, sizeof hkGpu); if (hkGpu == 1) hakiosAttachGpuPresenter(video, parent);}   // v51
                        activeLegacyDisplay = display;''')

# K-m4u: raw voter only, OVL always, the rest behind hm4u=1
a = s.index('    static const struct {const char *name; uint64_t base;} ovl[2]')
b = s.index('    IOLog("K-m4u: shot %u done\\n", shot);')
ovl_block = s[a:b]
s = s[:a] + s[b:]
rep('void hakios_m4u_report(unsigned shot) {', 'static void hakios_m4u_ovl(unsigned shot) {\n' + ovl_block + '}\nvoid hakios_m4u_report(unsigned shot) {')
rep('''    IOLog("K-m4u: shot %u power voter 0x10321410 = %08x (%s)\\n", shot, pw, on ? "display domain on" : "NOT on: nothing else read");
    if (!on) return;
''', '''    IOLog("K-m4u: shot %u power voter 0x10321410 = %08x (raw; v50 read 0x80000000 with the display running, so 0x80000079 is no gate) %s\\n", shot, pw, on ? "" : "");
    hakios_m4u_ovl(shot);   // v51: OVL is proven readable (v49), always
    unsigned hm4u = 0;
    PE_parse_boot_argn("hm4u", &hm4u, sizeof hm4u);
    if (hm4u != 1) {IOLog("K-m4u: shot %u larb/IOMMU/SMI reads skipped (no per-block clock/power status can be checked; hm4u=1 forces them)\\n", shot); return;}
''')
open(p, 'w').write(s)

t = open(root + '/scripts/v50-menu.sh').read()
a = "'HakiOS v50 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz, vsync 60 Hz, K-m4u read-only diagnostics, 300 s (back after ~315 s)'"
assert t.count(a) == 1
t = t.replace(a, "'HakiOS v51 GPU COMPOSITING + GPU HAND-OFF PRESENTER (sheng-fb-gpu=1) ON 8 CPUs, 820 MHz, 300 s (back after ~315 s)'")
b = 'assert len(m8v_args) < 1000, len(m8v_args)\n'
assert t.count(b) == 1
t = t.replace(b, b + "m8g_args = m8g_args + ' sheng-fb-gpu=1'   # v51: option D stage 1 (m8v keeps the v50 args)\nassert len(m8g_args) < 1000, len(m8g_args)\n")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v51: v50 menu, DEFAULT m8g + sheng-fb-gpu=1 (GPU hand-off presenter attached by the board package); every other entry args-identical.\n', 1)
open(root + '/scripts/v51-menu.sh', 'w').write(t)
print('v51 patch applied')
