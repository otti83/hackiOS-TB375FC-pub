#!/usr/bin/env python3
r'''HakiOS v56 on top of v55r (3661f67): read-only DRAM/GPU diagnostics plus two opt-in knobs, all off by default.
1. package/LegacyDisplayProbe.cpp
   - hkMemThread: K-mem line at boot (3.5 s) and every 10 s until the STOP: the DVFSRC (0x1c00f000: +0x0 CONTROL, +0x8, +0x18 SW_REQ, +0x80, +0x5f0 LEVEL)
     decoded with the vendor OPP table (Android's /sys/kernel/helio-dvfsrc/dvfsrc_opp_table, 42 rows: LEVEL & 0x3f = the OPP number counted from the highest;
     Android reads CONTROL 0x669c02ab = block on, LEVEL 8 = 725 mV / 5500 Mbit/s). Read only. No DRAMC / EMI meter: the DRAMC frequency meter needs register writes.
   - hperf bit 3 (value 8, off by default; hperf=15 = the v55r requests + this): the DVFSRC INIT SIP call (SMC 0xC2000506, x1 = 0; mtk-dvfsrc.c probe and buntOS-TB375FC
     patch 0220 / DESIGN v1.80) once, only if the in-run thermal guard validated. INIT turns the block on and holds the top level (OPP 2 = 800 mV / 8533 Mbit/s);
     the START call is NOT made. There is no un-INIT call: it lasts until the PSCI reset at the STOP re-initialises the SoC (logged K-mem before / after).
2. package/Mali/Mali.cpp
   - trace lines for the unlock window (htsyn+0.8 s .. +3 s, at most 400 lines): every GROUP_SUBMIT (time, group id, address space, queue, stream size, sequence number, time
     since the previous submit) and every FENCE_WAIT (group, queue, sequence number, how long it waited, signalled or not). Log only.
   - boot-arg mfs=<ms> (default 0 = unchanged): the fence wait polls with IODelay(20) steps for up to <ms> ms before it falls back to IOSleep(1) steps (the
     existing fence wait spins 200 us and then sleeps in 1 ms steps: a fence that completes 0.3 ms after the spin ends is seen up to ~1 ms late).
3. scripts/v56-menu.sh: default m8g = v55r with mali-sched-wait=1 (v55w) and hperf=7.
Usage: v56-patch.py <device repo>'''
import sys
root = sys.argv[1]


def patch(path, edits):
    s = open(path).read()
    for a, b in edits:
        assert s.count(a) == 1, (path, a[:90])
        s = s.replace(a, b)
    open(path, 'w').write(s)


# ---------------------------------------------------------------- Mali.cpp
trace_code = r'''// ---- HakiOS v56: GPU job trace for the unlock window (log only; boot-arg mfs for the fence poll) ----
uint64_t hkMaliUs() {
  uint64_t ns = 0;
  absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
  return ns / 1000;
}
bool hkMaliTraceOn(uint64_t us) {
  static unsigned synth = 0xffffffffu;
  if (synth == 0xffffffffu) {synth = 240; PE_parse_boot_argn("htsyn", &synth, sizeof synth);}
  const uint64_t from = (uint64_t)synth * 1000000 + 800000, to = (uint64_t)synth * 1000000 + 3000000;
  return synth && us >= from && us < to;
}
unsigned gTraceLines;
uint64_t gTraceLastSubmit;
void traceSubmit(const Group *g, unsigned q, uint32_t csSize, uint64_t seq) {
  const uint64_t us = hkMaliUs();
  if (!hkMaliTraceOn(us) || gTraceLines >= 400) return;
  ++gTraceLines;
  printf("mali: trace: t=%llu.%06llu submit g%u as%u q%u seq %llu cs %u B +%lluus\n", (unsigned long long)(us / 1000000), (unsigned long long)(us % 1000000), g->id,
         g->ctx ? g->ctx->as : 99u, q, (unsigned long long)seq, csSize, (unsigned long long)(gTraceLastSubmit ? us - gTraceLastSubmit : 0));
  gTraceLastSubmit = us;
}
void traceWait(uint32_t group, uint32_t queue, uint64_t seq, uint64_t began, bool signaled) {
  const uint64_t us = hkMaliUs();
  if (!hkMaliTraceOn(us) || gTraceLines >= 400) return;
  ++gTraceLines;
  printf("mali: trace: t=%llu.%06llu fence g%u q%u seq %llu waited %lluus %s\n", (unsigned long long)(us / 1000000), (unsigned long long)(us % 1000000), group, queue,
         (unsigned long long)seq, (unsigned long long)(us - began), signaled ? "signalled" : "NOT signalled");
}

'''
patch(root + '/package/Mali/Mali.cpp', [
    ('IOReturn MaliClient::fenceWait(const mali_fence_wait_in &i, mali_fence_wait_out *o) {', trace_code + 'IOReturn MaliClient::fenceWait(const mali_fence_wait_in &i, mali_fence_wait_out *o) {'),
    ('      ++boSubmits;\n', '      ++boSubmits;\n      traceSubmit(g, i.queue, i.cs_size, o.seqno);   // v56\n'),
    ('''  uint64_t waited = 0;
  while (*done < i.seqno && waited < i.timeout_us) {
    if (waited < 200) { IODelay(10); waited += 10; }
    else { IOSleep(1); waited += 1000; }
  }
  o->done_seqno = *done;
  o->signaled = *done >= i.seqno;''', '''  uint64_t waited = 0;
  // v56: mfs=<ms> (default 0: unchanged) polls in 20 us steps for that long before the 1 ms sleeps
  static unsigned mfs = 0xffffffffu;
  if (mfs == 0xffffffffu) {mfs = 0; PE_parse_boot_argn("mfs", &mfs, sizeof mfs);}
  const uint64_t spinUs = mfs ? (uint64_t)mfs * 1000 : 200, stepUs = mfs ? 20 : 10;
  const uint64_t traceBegan = hkMaliUs();
  while (*done < i.seqno && waited < i.timeout_us) {
    if (waited < spinUs) { IODelay(stepUs); waited += stepUs; }
    else { IOSleep(1); waited += 1000; }
  }
  traceWait(i.group, i.queue, i.seqno, traceBegan, *done >= i.seqno);   // v56
  o->done_seqno = *done;
  o->signaled = *done >= i.seqno;'''),
])

# ---------------------------------------------------------------- LegacyDisplayProbe.cpp
mem_code = r'''// ---- HakiOS v56: DVFSRC state (read only) and the opt-in INIT call (hperf bit 3) ----
static unsigned hkDdr;   // hperf bit 3
static volatile uint32_t *hkDv;
// The vendor OPP table (Android /sys/kernel/helio-dvfsrc/dvfsrc_opp_table): vcore in mV and DRAM data rate in Mbit/s per OPP number (0 = the highest).
static const uint16_t hkOppMv[42] = {800, 750, 800, 750, 800, 750, 800, 750, 725, 800, 750, 725, 650, 800, 750, 725, 650, 600, 800, 750, 725, 650, 600, 575, 800, 750, 725, 650, 600, 575,
                                     800, 750, 725, 650, 600, 575, 800, 750, 725, 650, 600, 575};
static const uint16_t hkOppMbps[42] = {8533, 6400, 8533, 6400, 6400, 6400, 5500, 5500, 5500, 4100, 4100, 4100, 4100, 3094, 3094, 3094, 3094, 3094, 2133, 2133, 2133, 2133, 2133, 2133,
                                       1866, 1866, 1866, 1866, 1866, 1866, 1600, 1600, 1600, 1600, 1600, 1600, 800, 800, 800, 800, 800, 800};
static bool hkDvMap(void) {
    if (hkDv) return true;
    IOLog("K-mem: marker: about to map the DVFSRC page 0x1c00f000\n");
    hkDv = (volatile uint32_t *)ml_io_map((vm_offset_t)0x1c00f000, 0x1000);
    return hkDv != nullptr;
}
static void hkMemLine(const char *tag) {
    if (!hkDvMap()) {IOLog("K-mem: %s ml_io_map of the DVFSRC failed\n", tag); return;}
    static bool first = true;
    if (first) {first = false; IOLog("K-mem: marker: about to read the DVFSRC registers (+0x0, +0x8, +0x18, +0x80, +0x5f0)\n");}
    const uint32_t c0 = hkDv[0x0 / 4], c8 = hkDv[0x8 / 4], rq = hkDv[0x18 / 4], v80 = hkDv[0x80 / 4], lvl = hkDv[0x5f0 / 4];
    const unsigned opp = lvl & 0x3f;
    const bool known = opp < 42;
    IOLog("K-mem: t=%llu s %s dvfsrc +0x0 %08x +0x8 %08x SW_REQ %08x +0x80 %08x LEVEL %08x -> OPP %u: vcore %u mV, DRAM %u Mbit/s%s\n", hkUptimeS(), tag, c0, c8, rq, v80, lvl, opp,
          known ? hkOppMv[opp] : 0u, known ? hkOppMbps[opp] : 0u, known ? "" : " (not an OPP number)");
}
static void hkMemThread(void *, int) {
    IOSleep(3500);
    hkMemLine("boot");
    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    for (;;) {
        IOSleep(10000);
        hkMemLine("10s");
        if (stop && hkUptimeS() + 10 >= stop) break;
    }
}
// hperf bit 3: the DVFSRC INIT SIP call (mtk-dvfsrc.c probe; buntOS-TB375FC 0220 / DESIGN v1.80: it turns the block on and holds the top level; START is not sent).
static void hkDvfsrcInit(void) {
    if (!__atomic_load_n(&hkTempValid, __ATOMIC_ACQUIRE)) {IOLog("K-mem: DVFSRC INIT NOT made: no validated thermal guard\n"); return;}
    if (!hkDvMap()) return;
    hkMemLine("before-init");
    IOLog("K-mem: marker: about to make the DVFSRC INIT SMC (0xc2000506, 0; x2..x7 = 0 as arm_smccc_smc passes them)\n");
    // x0..x7 are all inputs and outputs (Linux's arm_smccc_smc passes zeros in x2..x7), x8..x17 are clobbered; nothing between the declarations and the SMC.
    register uint64_t x0 __asm__("x0") = 0xC2000506ULL;   // MTK_SIP_SMC_CMD(0x506), SMC64, fast, SIP owner
    register uint64_t x1 __asm__("x1") = 0;               // MTK_SIP_DVFSRC_INIT
    register uint64_t x2 __asm__("x2") = 0, x3 __asm__("x3") = 0, x4 __asm__("x4") = 0, x5 __asm__("x5") = 0, x6 __asm__("x6") = 0, x7 __asm__("x7") = 0;
    __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x4), "+r"(x5), "+r"(x6), "+r"(x7) : : "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
    IOLog("K-mem: DVFSRC INIT returned %llx (0 = ok), DRAM type %llx\n", (unsigned long long)x0, (unsigned long long)x1);
    IOSleep(50);
    hkMemLine("after-init");
}
'''
patch(root + '/package/LegacyDisplayProbe.cpp', [
    ('static void hkPerfThread(void *, int) {', mem_code + 'static void hkPerfThread(void *, int) {'),
    ('        hkPerfDomains("request", perf, true);', '        if (hkDdr) hkDvfsrcInit();   // v56: hperf bit 3\n        hkPerfDomains("request", perf, true);'),
    ('    hkMask = perf & 7;   // v54: bit 2 = the prime domain; bit 3 (DRAM) no longer exists\n',
     '    hkMask = perf & 7;   // v54: bit 2 = the prime domain\n    hkDdr = (perf >> 3) & 1;   // v56: bit 3 = the DVFSRC INIT call, only with a validated thermal guard\n'),
    ('    th = nullptr;\n    if (hk_kernel_thread_start(hkTempThread, nullptr, &th) == 0)',
     '    th = nullptr;\n    if (hk_kernel_thread_start(hkMemThread, nullptr, &th) == 0) hk_thread_deallocate(th);   // v56: K-mem\n    else IOLog("K-mem: kernel_thread_start failed\\n");\n    th = nullptr;\n    if (hk_kernel_thread_start(hkTempThread, nullptr, &th) == 0)'),
])

# ---------------------------------------------------------------- menus
t = open(root + '/scripts/v55r-menu.sh').read()
a = "m8g_args = m8g_args + ' hperf=7'"
i = t.index(a)
j = t.index('\n', i)
add = ("\nassert m8g_args.count(' mali-sched-wait=2 ') == 1, m8g_args\n"
       "m8g_args = m8g_args.replace(' mali-sched-wait=2 ', ' mali-sched-wait=1 ', 1)   # v56 (= v55w): the render server's buffers count as scheduled at submit\n"
       "assert len(m8g_args) < 1000, len(m8g_args)")
t = t[:j] + add + t[j:]
old_title = "'HakiOS v55r "
assert t.count(old_title) == 1
base = t.replace(old_title, "'HakiOS v56 ")
base = base.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v56: the v55r menu, DEFAULT m8g with mali-sched-wait=1 (v55w) and hperf=7; K-mem / GPU trace diagnostics are in the kernel.\n', 1)
open(root + '/scripts/v56-menu.sh', 'w').write(base)
# v56d: hperf bit 3 (the DVFSRC INIT call, only with a validated thermal guard)
assert base.count("' hperf=7'") == 1
d = base.replace("' hperf=7'", "' hperf=15'").replace("'HakiOS v56 ", "'HakiOS v56d ").replace('(hperf=7:', '(hperf=15 = + the DVFSRC INIT call for the top DRAM level;')
d = d.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v56d: the v56 menu with hperf=15 (bit 3: DVFSRC INIT, only with a validated guard).\n', 1)
open(root + '/scripts/v56d-menu.sh', 'w').write(d)
# v56f: mfs=20 (the fence wait spins 20 ms in 20 us steps before sleeping)
f = base.replace("m8g_args = m8g_args + ' hperf=7'", "m8g_args = m8g_args + ' hperf=7 mfs=20'")
f = f.replace("'HakiOS v56 ", "'HakiOS v56f ").replace('(hperf=7:', '(mfs=20: the fence wait polls 20 ms in 20 us steps; hperf=7:')
f = f.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v56f: the v56 menu with mfs=20 (fence wait polling).\n', 1)
open(root + '/scripts/v56f-menu.sh', 'w').write(f)
print('v56 patch applied')
