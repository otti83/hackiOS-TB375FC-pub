"""HakiOS local patch 1 for Ken-u/Mali 7167b67 Mali.cpp on the MT6897 (Mali-G615): only the SoC glue changes.

Usage: python3 patch_mali_mt6897.py <Mali.cpp in> <Mali.cpp out>
1. kGpuPhys 0xfb000000 (RK3588) -> 0x13000000 (MT6897 DT mali@13000000).
2. mali_start(): the RK3588 PMU/CRU mapping, setClocks() and powerDomainOn() are replaced by mt6897_gpu_power_on()
   (package/Mt6897GpuPower.cpp: GPUEB IPI, device-verified in v24). Clocks/DVFS belong to GPUEB on this SoC.
3. dumpNoc(): the default becomes 0 (the RK3588 NoC addresses 0xfdf35000.. are not on this SoC; reading them could fault).
4. boPoolInit(): the default pool becomes 64 MiB (mali-pool still overrides; 512 MiB is the RK3588 board's choice).
Everything else (firmware, MMU, CSG, user client, accelerator) is unchanged.

HakiOS local patch 2 (v29, notes/gpu/v29-build.md): diagnostics for the PanVK compute result (v28: 1008 of 1024 words never left
0xdeadbeef). PanVK binds its buffers without DRM_PANTHOR_VM_BIND_OP_MAP_UNCACHED, so Ken-u/Mali maps them GPU write-back (AS_MEMATTR
index 1 = 0x9f: WB, SH_CPU_INNER, which is Panthor's *coherent* translation) while the CPU side is write-combined; the kernel API tests
only ever used MALI_BIND_UNCACHED. Ken-u/Mali never writes COHERENCY_ENABLE (its reset value is implementation defined; the MT6897 DT
says system-coherency = <0> = ACE-Lite). With the boot-args below absent and no "hakios-diag" line from userland, nothing behaves
differently from patch 1 (only log lines are added).
5. kMemAttr is copied into a variable gMemAttr that asEnable() programs (boot-arg mali-memattr=<16 hex digits> sets it).
6. The mali-leaf override of ctxMapBo() becomes the variable gLeafForce (same boot-arg, same meaning) so the diagnostics can set it.
7. mali_start(): before the L2 power-up, log COHERENCY_FEATURES/COHERENCY_ENABLE/L2_CONFIG/ASN_HASH as reset left them; boot-arg
   mali-coherency=0|1|31 writes COHERENCY_ENABLE there (Panthor's panthor_gpu_coherency_set() place). After the L2 test, one register dump.
8. MALI_LOG: with boot-arg mali-diag=1, a line "hakios-diag <cmd>" from a client runs <cmd> under the driver lock:
   regs (power/ready/coherency/L2 config/fault registers + faultReport()), flush (GPU_CMD clean+invalidate of L2 and the load/store
   caches, as m2b does), leaf=0|1|2 (gLeafForce, for later binds), memattr=<hex> (host flush, then every address space a context holds is
   re-programmed with asEnable(): lock, flush, MEMATTR, UPDATE).

Patch 2, v30 additions (notes/gpu/v30-build.md). v29 on the device: COHERENCY_ENABLE reads 0 after reset, and with memattr index 1 = 0x9f
the CPU saw stale words of the GPU's results; "hakios-diag memattr=4c4c4c4c9c4c8f4c" (index 1 = 0x8f) made the compute and the host-pointer
tests pass. The graphics test then timed out (vkWaitForFences -> VK_TIMEOUT) with no fault reported.
9.  The default memattr follows Panthor's mair_to_memattr() (tb375fc-linux drivers/gpu/drm/panthor/panthor_mmu.c:2098-2138) for a
    NON-coherent GPU whenever COHERENCY_ENABLE does not read 1 (ACE) after the optional mali-coherency write: every write-back entry of
    the io-pgtable MAIR gets SH_MIDGARD_INNER instead of SH_CPU_INNER, i.e. index 1 0x9f -> 0x8f and index 3 0x9c -> 0x8c (Panthor applies
    the rule to all eight entries alike; Ken-u/Mali's PTEs only use indexes 0 and 1): 0x4c4c4c4c8c4c8f4c. Panthor itself takes "coherent"
    from the DT's dma-coherent, which the TB375FC/MT6897 GPU node does not have (panthor_gpu.c panthor_gpu_coherency_init()), so Panthor
    would pick the same value here. The value goes to every address space asEnable() programs, the MCU's AS0 included (Panthor's
    FW VM gets the same memattr). boot-arg mali-memattr still overrides; it is now read as a string (PE_parse_boot_arg_str, so XNU never
    turns a value that starts with a digit into a number) and must be exactly 16 hex digits (an optional 0x before them).
10. "hakios-diag memattr=": exactly 16 hex digits, or "same" (re-program the value the address spaces have now: a control that separates
    the effect of re-programming + flushing from the value) or "boot" (back to the value chosen at boot). It does nothing but print when
    the host cache flush before it did not complete or a job is still pending (reviewer v29 review; v30 review: GPU_STATUS bit 0 stays set while the MCU runs).
11. "hakios-diag cs": for every CSG slot that holds a group: a CSG_STATUS_UPDATE, then CSG req/ack/doorbell/irq/state/endpoint words, and
    for each of its streams CS req/ack and the events pending in them (TILER_OOM, PROTM_PENDING, FATAL, FAULT), CS_STATUS_WAIT /
    REQ_RESOURCE / WAIT_SYNC / SCOREBOARDS / BLOCKED_REASON / CMD_PTR, CS_FAULT / CS_FATAL with their info words, the heap words of the
    output page (HEAP_VT_START/VT_END/FRAG_END/HEAP_ADDRESS) and of the input page (HEAP_START/END), the ring (insert/extract/active, jobs
    done of given) and Ken-u's jobDump(); the tiler heaps of that address space (chunks, the heap context's eight words, the first chunk
    headers); the global interface req/ack; then hkRegs() (power/ready/faults/AS). Layouts: Ken-u/Mali's CsInput/CsOutput/CsgInput/
    CsgOutput, which are Panthor's panthor_fw.h structs; the fields after fatal_info (reserved3[10], heap_vt_start 0xc0, heap_vt_end 0xc4,
    heap_frag_end 0xcc, heap_address 0xd0) are read at those offsets (panthor_fw.h:79-125, same in Arm kbase mali_csf_registers.h
    CS_HEAP_VT_START..CS_HEAP_ADDRESS).
12. boot-arg mali-oom=1 (entry g of v30 only): Ken-u/Mali answers no CS TILER_OOM request (its heapCreate comment: "nobody handles yet").
    With mali-oom=1 a thread call (Ken-u's mali-sample pattern) looks every 2 ms, under gLock, for streams with (req ^ ack) & TILER_OOM
    and answers them as Panthor does (panthor_sched.c group_process_tiler_oom() + panthor_heap.c panthor_heap_grow(),
    panthor_alloc_heap_chunk(..., false)): the heap is found by HEAP_ADDRESS (its context VA), one more chunk of the heap's size is made and
    mapped like Ken-u's heapCreate() chunks (header zero, no next), HEAP_START = HEAP_END = chunk VA | chunk size >> 12, or 0 when the
    heap is at max_chunks (-ENOMEM: the firmware falls back to its exception handler / waiting for fragments); then the TILER_OOM ack is
    copied into req, the CSG doorbell bit of the stream is toggled and the slot's doorbell rung. Counters that Panthor calls invalid
    (frag_end > vt_end or vt_end >= vt_start) or an unknown heap: printed, not answered (Panthor marks the queue fatal). Not ported:
    Panthor's target_in_flight check (Ken-u/Mali does not keep the value; PanVK passes 65535). "hakios-diag cs" runs the same service
    after its dump when mali-oom=1.
"""
import sys

src, dst = sys.argv[1], sys.argv[2]
t = open(src).read()

def rep(old, new):
    global t
    assert t.count(old) == 1, ('not found exactly once', old[:80], t.count(old))
    t = t.replace(old, new)

rep('constexpr uint64_t kGpuPhys = 0xfb000000ULL;',
    'constexpr uint64_t kGpuPhys = 0x13000000ULL;   // HakiOS MT6897: DT mali@13000000 (RK3588: 0xfb000000)')

rep('''  gPmu = reinterpret_cast<volatile uint32_t *>(ml_io_map(kPmuPhys, 0x400));
  gCru = reinterpret_cast<volatile uint32_t *>(ml_io_map(kCruPhys, 0x1000));
  if (!gPmu || !gCru) { printf("mali: cannot map the PMU (%p) or CRU (%p)\\n", (void *)gPmu, (void *)gCru); return; }
  setClocks();
  if (!powerDomainOn()) return;
''', '''  // HakiOS MT6897: the GPU power and clocks belong to GPUEB; Mt6897GpuPower.cpp powers MFG1 on through its IPI (RK3588: PMU domain 12 + CRU).
  if (!mt6897_gpu_power_on()) { printf("mali: MT6897 GPU power-on through GPUEB failed\\n"); return; }
''')
rep('extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);\n',
    'extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);\n'
    'extern "C" bool mt6897_gpu_power_on(void);   // HakiOS MT6897: package/Mt6897GpuPower.cpp\n')

rep('''  unsigned which = 1;
  PE_parse_boot_argn("mali-noc", &which, sizeof which);''',
    '''  unsigned which = 0;   // HakiOS MT6897: the RK3588 NoC nodes below do not exist here (upstream default 1)
  PE_parse_boot_argn("mali-noc", &which, sizeof which);''')

rep('''  unsigned mib = 512;
  PE_parse_boot_argn("mali-pool", &mib, sizeof mib);''',
    '''  unsigned mib = 64;   // HakiOS MT6897: upstream 512 (RK3588 board)
  PE_parse_boot_argn("mali-pool", &mib, sizeof mib);''')

rep('printf("mali: Mali-G610 bring-up, level %u\\n", on);',
    'printf("mali: Mali-G615 (MT6897, HakiOS patch 1 on Ken-u/Mali 7167b67) bring-up, level %u\\n", on);')

# ---------------------------------------------------------------------------------------------------- HakiOS patch 2 (v29)
rep('printf("mali: Mali-G615 (MT6897, HakiOS patch 1 on Ken-u/Mali 7167b67) bring-up, level %u\\n", on);',
    'printf("mali: Mali-G615 (MT6897, HakiOS patches 1+2 (v30) on Ken-u/Mali 7167b67) bring-up, level %u\\n", on);')

# 5. gMemAttr (+ v30 item 9: the non-coherent translation)
rep('constexpr uint64_t kMemAttr = 0x4c4c4c4c9c4c9f4cULL;\n',
    r'''constexpr uint64_t kMemAttr = 0x4c4c4c4c9c4c9f4cULL;
// HakiOS patch 2: what asEnable() programs. Index 1 (0x9f, write-back with SH_CPU_INNER) is Panthor's translation for a *coherent* GPU.
// v30: Panthor's mair_to_memattr() for a NON-coherent GPU (panthor_mmu.c:2098-2138) gives SH_MIDGARD_INNER to every write-back entry of
// the same io-pgtable MAIR: index 1 0xff -> 0x8f, index 3 0xf4 -> 0x8c, the rest 0x4c as before. mali_start() picks it unless
// COHERENCY_ENABLE reads 1 (ACE); boot-arg mali-memattr or a "hakios-diag memattr=" line changes it.
constexpr uint64_t kHkMemAttrNonCoherent = 0x4c4c4c4c8c4c8f4cULL;
uint64_t gMemAttr = kMemAttr;
uint64_t gHkBootMemAttr = kMemAttr;   // v30: what mali_start() chose ("hakios-diag memattr=boot")
''')
rep('  gpuWrite64(asReg(as, kAsMemattr), kMemAttr);\n', '  gpuWrite64(asReg(as, kAsMemattr), gMemAttr);   // HakiOS patch 2 (was kMemAttr)\n')
rep('''           static_cast<unsigned long long>(kMemAttr));''', '''           static_cast<unsigned long long>(gMemAttr));''')

# v30: PE_parse_boot_arg_str (pexpert/gen/bootargs.c) is declared only under XNU_KERNEL_PRIVATE; the kernel has it.
rep('extern "C" bool mt6897_gpu_power_on(void);   // HakiOS MT6897: package/Mt6897GpuPower.cpp\n',
    'extern "C" bool mt6897_gpu_power_on(void);   // HakiOS MT6897: package/Mt6897GpuPower.cpp\n'
    'extern "C" boolean_t PE_parse_boot_arg_str(const char *arg_string, char *arg_ptr, int size);   // HakiOS patch 2 (v30): string boot-args\n')

# 6. gLeafForce
rep('uint64_t gBindPages[2];', 'unsigned gLeafForce = 99;   // HakiOS patch 2: mali-leaf, settable by "hakios-diag leaf=" (99: boot-arg not read yet)\nuint64_t gBindPages[2];')
rep('''  static unsigned leafForce = 99;
  if (leafForce == 99) { leafForce = 0; PE_parse_boot_argn("mali-leaf", &leafForce, sizeof leafForce); }
''', '''  if (gLeafForce == 99) { gLeafForce = 0; PE_parse_boot_argn("mali-leaf", &gLeafForce, sizeof gLeafForce); }   // HakiOS patch 2: a global
  const unsigned leafForce = gLeafForce;
''')

# register dump, host flush, hex parsing: next to the other AS helpers
rep('bool startMcu() {\n', r'''// ---- HakiOS patch 2 (v29): register dumps and the "hakios-diag" switches (package/Mali/patch_mali_mt6897.py, notes/gpu/v29-build.md).
// Offsets as Arm kbase / Panthor: SHADER_PWRTRANS 0x200, SHADER_PWRACTIVE 0x240, L2_PWRACTIVE 0x260, STACK_READY 0xe10, STACK_PWRTRANS 0xe40,
// COHERENCY_ENABLE 0x304, L2_CONFIG 0x48, ASN_HASH 0x2c0.., LATEST_FLUSH 0x38. Reads only.
enum : uint32_t { kHkShaderTrans = 0x200, kHkShaderActive = 0x240, kHkL2Active = 0x260, kHkStackReady = 0xe10, kHkStackTrans = 0xe40,
                  kHkCoherencyEnable = 0x304, kHkL2Config = 0x48, kHkAsnHash0 = 0x2c0, kHkLatestFlush = 0x38 };
// A memattr as text: exactly 16 hex digits (all eight attribute bytes), an optional 0x before them. v30: shorter values are refused (a
// short value would leave the upper indexes 0, which is not a non-cacheable attribute).
bool hkHex(const char *s, uint64_t *out) {
  uint64_t v = 0;
  unsigned n = 0;
  if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s += 2;
  for (; *s && n < 16; ++s, ++n) {
    const char d = *s;
    const unsigned x = d >= '0' && d <= '9' ? d - '0' : d >= 'a' && d <= 'f' ? d - 'a' + 10 : d >= 'A' && d <= 'F' ? d - 'A' + 10 : 99;
    if (x == 99) return false;
    v = (v << 4) | x;
  }
  if (n != 16 || *s) return false;
  *out = v;
  return true;
}
void hkRegs(const char *when) {
  printf("mali: hakios regs (%s): shader present %#x ready %#x trans %#x active %#x | stack present %#x ready %#x trans %#x | l2 ready %#x trans %#x active %#x | tiler ready %#x\n",
         when, gpu(kShaderPresent), gpu(kShaderReady), gpu(kHkShaderTrans), gpu(kHkShaderActive), gpu(kStackPresent), gpu(kHkStackReady), gpu(kHkStackTrans), gpu(kL2Ready),
         gpu(kL2PwrTrans), gpu(kHkL2Active), gpu(kTilerReady));
  printf("mali: hakios regs (%s): coherency features %#x enable %#x | L2_CONFIG %#x ASN_HASH %#x %#x %#x | GPU status %#x latest flush %#x, gpu fault %#x at %#x%08x | irq raw gpu %#x job %#x mmu %#x | MCU status %u\n",
         when, gpu(kCoherencyFeatures), gpu(kHkCoherencyEnable), gpu(kHkL2Config), gpu(kHkAsnHash0), gpu(kHkAsnHash0 + 4), gpu(kHkAsnHash0 + 8), gpu(kStatus), gpu(kHkLatestFlush),
         gpu(kGpuFaultStatus), gpu(kGpuFaultAddr + 4), gpu(kGpuFaultAddr), gpu(kIntRaw), gpu(kJobIntRaw), gpu(kMmuIntRaw), gpu(kMcuStatus));
  for (unsigned as = 0; as < 8; ++as)
    printf("mali: hakios regs (%s): AS%u memattr %#x%08x transcfg %#x%08x status %#x fault %#x at %#x%08x\n", when, as, gpu(asReg(as, kAsMemattr) + 4), gpu(asReg(as, kAsMemattr)),
           gpu(asReg(as, kAsTranscfg) + 4), gpu(asReg(as, kAsTranscfg)), gpu(asReg(as, kAsStatus)), gpu(asReg(as, kAsFaultStatus)), gpu(asReg(as, kAsFaultAddress) + 4),
           gpu(asReg(as, kAsFaultAddress)));
}
// GPU_CMD FLUSH_CACHES: L2 and load/store caches clean + invalidate, other caches invalidate (m2b's command), then CLEAN_CACHES_COMPLETED.
bool hkFlush() {
  gpuWrite(kIntClear, 1u << 17);
  gpuWrite(kCmd, 4u | ((3u | (3u << 4) | (2u << 8)) << 8));
  return waitUs(200000, [] { return (gpu(kIntRaw) & (1u << 17)) != 0; });
}

bool startMcu() {
''')

# 7. coherency state before the L2 power-up, optional COHERENCY_ENABLE / memattr boot-args, a dump after the L2 test
rep(r'''  printf("mali: soft reset done\n");
  identify();
''', r'''  printf("mali: soft reset done\n");
  identify();
  {
    // HakiOS patch 2 (v29): what reset left in the coherency and L2 configuration (Ken-u/Mali never writes them; Panthor writes
    // COHERENCY_ENABLE here, before the L2 power-up). boot-arg mali-coherency=0 (ACE-Lite) / 1 (ACE) / 31 (none) writes it.
    printf("mali: coherency after reset: features %#x, COHERENCY_ENABLE %#x (0 ACE-Lite, 1 ACE, 31 none; MT6897 DT system-coherency = 0), L2_CONFIG %#x, ASN_HASH %#x %#x %#x\n",
           gpu(kCoherencyFeatures), gpu(kHkCoherencyEnable), gpu(kHkL2Config), gpu(kHkAsnHash0), gpu(kHkAsnHash0 + 4), gpu(kHkAsnHash0 + 8));
    unsigned coherency = 99;
    if (PE_parse_boot_argn("mali-coherency", &coherency, sizeof coherency)) {
      if (coherency == 0 || coherency == 1 || coherency == 31) {
        gpuWrite(kHkCoherencyEnable, coherency);
        printf("mali: mali-coherency=%u: COHERENCY_ENABLE now reads %#x\n", coherency, gpu(kHkCoherencyEnable));
      } else {
        printf("mali: mali-coherency=%u ignored (0, 1 or 31)\n", coherency);
      }
    }
    // v30 (item 9): Panthor's rule. COHERENCY_ENABLE 1 (ACE) keeps Ken-u/Mali's coherent value; 0 (the reset value on MT6897, read as
    // ACE-Lite by panthor_gpu_regs.h but never chosen by anyone here) and 31 (none) get the non-coherent translation.
    const uint32_t coherencyNow = gpu(kHkCoherencyEnable);
    const char *why = "Ken-u/Mali's: COHERENCY_ENABLE reads 1 (ACE)";
    if (coherencyNow != 1) { gMemAttr = kHkMemAttrNonCoherent; why = "Panthor mair_to_memattr() for a non-coherent GPU (index 1 0x8f, index 3 0x8c)"; }
    // mali-memattr is read as a string (PE_parse_boot_arg_str): PE_parse_boot_argn would turn a value that starts with a digit into a number.
    char text[24] = {};
    uint64_t memattr = 0;
    if (PE_parse_boot_arg_str("mali-memattr", text, sizeof text) && text[0]) {
      text[sizeof text - 1] = 0;
      if (hkHex(text, &memattr)) { gMemAttr = memattr; why = "mali-memattr"; }
      else printf("mali: mali-memattr=%s ignored (exactly 16 hex digits, 0x optional)\n", text);
    }
    gHkBootMemAttr = gMemAttr;
    printf("mali: address spaces will get memattr %#llx (%s; COHERENCY_ENABLE %#x)\n", static_cast<unsigned long long>(gMemAttr), why, coherencyNow);
  }
''')
rep('  if (l2) l2Test();\n', '  if (l2) l2Test();\n  hkRegs("after the L2 power-up");   // HakiOS patch 2\n')

# 8. "hakios-diag <cmd>" lines through MALI_LOG
rep('IOReturn MaliClient::externalMethod(uint32_t selector, IOExternalMethodArguments *a, IOExternalMethodDispatch *, OSObject *, void *) {\n',
    r'''// HakiOS patch 2 (v29): a MALI_LOG line "hakios-diag <cmd>" runs <cmd> (under gLock, as every MALI_LOG) when boot-arg mali-diag=1 is set.
// The v29 vk_test diagnostics (scripts/patch_vk_test_v29.py) use it to tell a GPU cache / coherency fault from a shader that did not run;
// v30 (scripts/patch_vk_test_v30.py) adds "memattr=same|boot" and "cs" (the CSG/CS state when a graphics fence times out).
static void hakiosDiag(const char *text) {
  static unsigned enabled = 99;
  if (enabled == 99) { enabled = 0; PE_parse_boot_argn("mali-diag", &enabled, sizeof enabled); }
  if (strncmp(text, "hakios-diag ", 12) != 0) return;
  if (!enabled) { printf("mali: hakios-diag: ignored (boot-arg mali-diag=1 is not set)\n"); return; }
  const char *cmd = text + 12;
  if (!strcmp(cmd, "regs")) {
    hkRegs("hakios-diag");
  } else if (!strcmp(cmd, "flush")) {
    const bool done = hkFlush();
    printf("mali: hakios-diag: GPU_CMD clean+invalidate of L2 and load/store caches %s\n", done ? "completed" : "did NOT complete in 200 ms");
  } else if (!strncmp(cmd, "leaf=", 5) && cmd[5] >= '0' && cmd[5] <= '2' && !cmd[6]) {
    gLeafForce = static_cast<unsigned>(cmd[5] - '0');
    printf("mali: hakios-diag: client buffers bound from now on: %s\n",
           gLeafForce == 2 ? "GPU-uncached (as mali-leaf=2)" : gLeafForce == 1 ? "GPU write-back (as mali-leaf=1)" : "as the client asks (default)");
  } else if (!strncmp(cmd, "memattr=", 8)) {
    // v30 (item 10): 16 hex digits, "same" (re-program what the address spaces have: the control) or "boot" (the value mali_start chose).
    // Nothing is re-programmed when the flush before it did not complete or a job is still pending on a queue (syncobj pages, as mali_fence_done reads them).
    uint64_t v = 0;
    const char *arg = cmd + 8;
    if (!strcmp(arg, "same")) v = gMemAttr;
    else if (!strcmp(arg, "boot")) v = gHkBootMemAttr;
    else if (!hkHex(arg, &v)) { printf("mali: hakios-diag: bad memattr \"%s\" (16 hex digits, same or boot)\n", arg); return; }
    const bool flushed = hkFlush();   // no line may stay in the L2 under the old attributes
    unsigned pending = 0;   // reviewer v30 review: GPU_STATUS bit 0 stays set while the MCU runs; idle = no queue has an unfinished job
    for (unsigned gi = 0; gi < kMaxGroupObjs; ++gi) {
      const Group &gr = gGroup[gi];
      if (!gr.used || !gr.sync.kva) continue;
      for (unsigned q = 0; q < gr.queues; ++q)
        if (*reinterpret_cast<volatile uint64_t *>(gr.sync.kva + q * 16) < gr.q[q].seqno) ++pending;
    }
    const bool idle = pending == 0;
    if (!flushed || !idle) {
      printf("mali: hakios-diag: memattr %#llx (%s) NOT programmed: flush before %s, jobs pending %u; the address spaces keep %#llx\n",
             static_cast<unsigned long long>(v), arg, flushed ? "completed" : "did NOT complete", pending,
             static_cast<unsigned long long>(gMemAttr));
      return;
    }
    gMemAttr = v;
    unsigned done = 0, failed = 0;
    for (unsigned as = 1; as < kAsCount; ++as)
      if (gAsCtx[as]) { if (asEnable(as, gAsCtx[as]->pt.pool.pa)) ++done; else ++failed; }
    printf("mali: hakios-diag: memattr %#llx (%s; flush before: completed, no job pending): %u address spaces re-programmed, %u failed\n", static_cast<unsigned long long>(v),
           arg, done, failed);
  } else if (!strcmp(cmd, "cs")) {
    hkCsDump("hakios-diag cs");   // v30 (item 11)
    if (hkOomEnabled()) hkOomService("hakios-diag cs");   // v30 (item 12)
  } else {
    printf("mali: hakios-diag: unknown command \"%s\"\n", cmd);
  }
}

IOReturn MaliClient::externalMethod(uint32_t selector, IOExternalMethodArguments *a, IOExternalMethodDispatch *, OSObject *, void *) {
''')
rep(r'''      printf("mali: user: %s\n", i.text);
      return kIOReturnSuccess;''', r'''      printf("mali: user: %s\n", i.text);
      hakiosDiag(i.text);   // HakiOS patch 2
      return kIOReturnSuccess;''')

# ---------------------------------------------------------------------------------------------------- HakiOS patch 2, v30 items 11 + 12
rep('// ---- M3a self-test\n', r'''// ---- HakiOS patch 2 (v30, items 11 and 12; notes/gpu/v30-build.md): "hakios-diag cs" and the tiler OOM answer of boot-arg mali-oom=1.
// CS request / ack event bits and the CS output words after fatal_info: Panthor panthor_fw.h:36-125 (= Arm kbase CS_REQ / CS_ACK,
// CS_HEAP_VT_START 0xc0, CS_HEAP_VT_END 0xc4, CS_HEAP_FRAG_END 0xcc, CS_HEAP_ADDRESS 0xd0 of the CS output page).
enum : uint32_t { kHkCsTilerOom = 1u << 26, kHkCsProtmPending = 1u << 27, kHkCsFatal = 1u << 30, kHkCsFault = 1u << 31,
                  kHkCsOutHeapVtStart = 0xc0, kHkCsOutHeapVtEnd = 0xc4, kHkCsOutHeapFragEnd = 0xcc, kHkCsOutHeapAddress = 0xd0 };
uint32_t hkOut32(const volatile CsOutput *o, uint32_t off) { return *reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(o) + off); }
uint64_t hkOut64(const volatile CsOutput *o, uint32_t off) { return *reinterpret_cast<const volatile uint64_t *>(reinterpret_cast<const volatile uint8_t *>(o) + off); }
const char *hkBlocked(uint32_t r) {
  static const char *const names[] = {"unblocked", "scoreboard wait", "progress wait", "sync wait", "deferred", "resource", "flush"};   // CS_STATUS_BLOCKED_REASON_*
  r &= 0xf;
  return r < 7 ? names[r] : "?";
}
bool hkOomEnabled() {
  static unsigned on = 99;
  if (on == 99) { on = 0; PE_parse_boot_argn("mali-oom", &on, sizeof on); }
  return on == 1;
}
struct HkOomStat { uint64_t events, grown, noMemory, refused; } gHkOomStat;

void hkCsDump(const char *when) {
  printf("mali: hakios cs (%s): global req %#x ack %#x doorbell req %#x ack %#x halt status %#x; tiler OOM answers so far (mali-oom=%u): %llu events, %llu chunks added, %llu no memory, %llu refused\n",
         when, gGlbInput->req, gGlbOutput->ack, gGlbInput->doorbellReq, gGlbOutput->doorbellAck, gGlbOutput->haltStatus, hkOomEnabled() ? 1u : 0u,
         static_cast<unsigned long long>(gHkOomStat.events), static_cast<unsigned long long>(gHkOomStat.grown), static_cast<unsigned long long>(gHkOomStat.noMemory),
         static_cast<unsigned long long>(gHkOomStat.refused));
  unsigned groups = 0;
  const Ctx *heapsShown[kMaxGroups] = {};
  for (unsigned slot = 0; slot < kMaxGroups; ++slot) {
    Group *g = gSlotGroup[slot];
    SlotView s;
    if (!g || !slotView(slot, s)) continue;
    ++groups;
    const bool updated = csgStatusUpdate(slot);   // Ken-u/Mali's CSG_STATUS_UPDATE: the stream status words below are current
    printf("mali: hakios cs (%s): CSG %u group %u AS%u %u queues: status update %s; req %#x ack %#x (differ %#x) doorbell req %#x ack %#x, cs irq req %#x ack %#x, state %#x, endpoint current %#x req %#x, resource dep %#x\n",
           when, slot, g->id, g->ctx ? g->ctx->as : 0u, g->queues, updated ? "answered" : "NOT answered in 50 ms", s.in->req, s.out->ack, s.in->req ^ s.out->ack, s.in->doorbellReq,
           s.out->doorbellAck, s.out->csIrqReq, s.in->csIrqAck, s.out->statusState, s.out->statusEndpointCurrent, s.out->statusEndpointReq, s.out->resourceDep);
    printf("mali: hakios cs (%s): CSG %u allow compute %#llx fragment %#llx other %#x, endpoint req %#x, config %#x\n", when, slot,
           static_cast<unsigned long long>(s.in->allowCompute), static_cast<unsigned long long>(s.in->allowFragment), s.in->allowOther, s.in->endpointReq, s.in->config);
    for (unsigned q = 0; q < g->queues; ++q) {
      CsView c;
      if (!csView(s, q, c)) continue;
      const uint32_t req = c.in->req, ack = c.out->ack, ev = (req ^ ack) & (kHkCsTilerOom | kHkCsProtmPending | kHkCsFatal | kHkCsFault);
      const uint32_t wait = c.out->statusWait;
      printf("mali: hakios cs (%s):  CSG %u CS %u: req %#x ack %#x (state %u/%u), events pending %#x%s%s%s%s, ack irq mask %#x config %#x\n", when, slot, q, req, ack, req & 7, ack & 7, ev,
             (ev & kHkCsTilerOom) ? " TILER_OOM" : "", (ev & kHkCsProtmPending) ? " PROTM_PENDING" : "", (ev & kHkCsFatal) ? " FATAL" : "", (ev & kHkCsFault) ? " FAULT" : "",
             c.in->ackIrqMask, c.in->config);
      printf("mali: hakios cs (%s):  CSG %u CS %u: cmd ptr %#llx, wait %#x (scoreboards %#x src %#x cond %#x%s%s%s%s), req resource %#x, wait sync ptr %#llx value %#x%08x, scoreboards %#x, blocked %u (%s)\n",
             when, slot, q, static_cast<unsigned long long>(c.out->statusCmdPtr), wait, wait & 0xffff, (wait >> 16) & 0xf, (wait >> 24) & 0xf, (wait & (1u << 28)) ? " progress" : "",
             (wait & (1u << 29)) ? " protm" : "", (wait & (1u << 30)) ? " sync64" : "", (wait & (1u << 31)) ? " sync" : "", c.out->statusReqResource,
             static_cast<unsigned long long>(c.out->statusWaitSyncPtr), c.out->statusWaitSyncValueHi, c.out->statusWaitSyncValue, c.out->statusScoreboards,
             c.out->statusBlockedReason, hkBlocked(c.out->statusBlockedReason));
      printf("mali: hakios cs (%s):  CSG %u CS %u: fault %#x (type %#x data %#x) info %#llx, fatal %#x (type %#x data %#x) info %#llx\n", when, slot, q, c.out->fault, c.out->fault & 0xff,
             c.out->fault >> 8, static_cast<unsigned long long>(c.out->faultInfo), c.out->fatal, c.out->fatal & 0xff, c.out->fatal >> 8, static_cast<unsigned long long>(c.out->fatalInfo));
      printf("mali: hakios cs (%s):  CSG %u CS %u: heap out: vt start %u vt end %u frag end %u address %#llx; heap in: start %#llx end %#llx\n", when, slot, q,
             hkOut32(c.out, kHkCsOutHeapVtStart), hkOut32(c.out, kHkCsOutHeapVtEnd), hkOut32(c.out, kHkCsOutHeapFragEnd),
             static_cast<unsigned long long>(hkOut64(c.out, kHkCsOutHeapAddress)), static_cast<unsigned long long>(c.in->heapStart), static_cast<unsigned long long>(c.in->heapEnd));
      const volatile RingInput *ri = reinterpret_cast<volatile RingInput *>(g->hw->iface[q].kva);
      const volatile RingOutput *ro = reinterpret_cast<volatile RingOutput *>(g->hw->iface[q].kva + 0x1000);
      const uint64_t done = *reinterpret_cast<volatile uint64_t *>(g->sync.kva + q * 16);
      printf("mali: hakios cs (%s):  CSG %u CS %u: ring %#llx size %#x, insert %#llx (driver %#llx), extract in %#llx out %#llx, active %u; jobs %llu of %llu\n", when, slot, q,
             static_cast<unsigned long long>(c.in->ringbufBase), c.in->ringbufSize, static_cast<unsigned long long>(ri->insert), static_cast<unsigned long long>(g->q[q].insert),
             static_cast<unsigned long long>(ri->extract), static_cast<unsigned long long>(ro->extract), ro->active, static_cast<unsigned long long>(done),
             static_cast<unsigned long long>(g->q[q].seqno));
      if (done < g->q[q].seqno) jobDump(*g, q, "hakios-diag cs");   // Ken-u/Mali: the stuck job's ring words and the start of the user's stream
    }
    // the tiler heaps of this address space, once per context
    bool shown = !g->ctx;
    for (unsigned k = 0; k < kMaxGroups && !shown; ++k) shown = heapsShown[k] == g->ctx;
    if (shown) continue;
    heapsShown[slot] = g->ctx;
    for (unsigned i = 0; i < kMaxHeaps; ++i) {
      const Heap &h = gHeap[i];
      if (!h.used || h.ctx != g->ctx || !g->ctx->heapPool) continue;
      const volatile uint32_t *w = reinterpret_cast<volatile uint32_t *>(g->ctx->heapPool->kva + (h.ctxVa - g->ctx->heapPoolVa));
      printf("mali: hakios cs (%s):  heap %u (AS%u): context %#llx [%#x %#x %#x %#x %#x %#x %#x %#x], %u chunks of %#x (max %u)\n", when, i, g->ctx->as,
             static_cast<unsigned long long>(h.ctxVa), w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7], h.chunkCount, h.chunkSize, h.maxChunks);
      for (uint32_t k = 0; k < h.chunkCount && k < 8; ++k) {
        if (!h.chunks[k] || !h.chunks[k]->kva) continue;
        const volatile uint64_t *hdr = reinterpret_cast<volatile uint64_t *>(h.chunks[k]->kva);
        printf("mali: hakios cs (%s):  heap %u chunk %u at %#llx: header %#llx %#llx\n", when, i, k, static_cast<unsigned long long>(h.chunkVa[k]),
               static_cast<unsigned long long>(hdr[0]), static_cast<unsigned long long>(hdr[1]));
      }
    }
  }
  if (!groups) printf("mali: hakios cs (%s): no group sits in a CSG slot\n", when);
  hkRegs(when);
}

// Panthor panthor_heap_grow() + panthor_alloc_heap_chunk(pool, heap, false) on Ken-u/Mali's Heap: one more chunk of the heap's size, made and
// mapped as heapCreate() makes its chunks (kernel region, kLeafCached; the header comes back zeroed: no next chunk). Returns the value
// Panthor gives the firmware (chunk VA | size in 4 KiB pages) or 0 when the heap is at max_chunks or memory ran out (-ENOMEM).
uint64_t hkHeapGrow(Heap &h) {
  if (h.chunkCount >= h.maxChunks || gHkOomStat.grown >= 64) return 0;   // reviewer v30: at most 64 grown chunks per boot
  Bo **chunks = IONewZero(Bo *, h.chunkCount + 1);
  uint64_t *chunkVa = IONewZeroData(uint64_t, h.chunkCount + 1);
  Bo *bo = (chunks && chunkVa) ? boCreate(h.chunkSize, nullptr) : nullptr;
  uint64_t va = 0;
  if (bo) {
    va = ctxKernelVaAligned(*h.ctx, h.chunkSize, h.chunkSize >= 0x200000 ? 0x200000 : 0x1000);
    if (!ctxMapKernelBo(*h.ctx, bo, va, kLeafCached)) { boRelease(bo); bo = nullptr; }
  }
  if (!bo) {
    if (chunks) IODelete(chunks, Bo *, h.chunkCount + 1);
    if (chunkVa) IODeleteData(chunkVa, uint64_t, h.chunkCount + 1);
    return 0;
  }
  for (uint32_t i = 0; i < h.chunkCount; ++i) { chunks[i] = h.chunks[i]; chunkVa[i] = h.chunkVa[i]; }
  chunks[h.chunkCount] = bo;
  chunkVa[h.chunkCount] = va;
  if (h.chunks) IODelete(h.chunks, Bo *, h.chunkCount);
  if (h.chunkVa) IODeleteData(h.chunkVa, uint64_t, h.chunkCount);
  h.chunks = chunks;
  h.chunkVa = chunkVa;
  ++h.chunkCount;
  __asm__ volatile("dsb sy" ::: "memory");
  return (va & ~0xfffull) | (h.chunkSize >> 12);
}

// Panthor group_process_tiler_oom() for every stream of every group in a slot whose TILER_OOM request is not yet acknowledged (gLock held).
void hkOomService(const char *when) {
  static unsigned shown;
  static uint32_t refusedAck[kMaxGroups][kMaxQueues];
  for (unsigned slot = 0; slot < kMaxGroups; ++slot) {
    Group *g = gSlotGroup[slot];
    SlotView s;
    if (!g || !g->ctx || !slotView(slot, s)) continue;
    for (unsigned q = 0; q < g->queues && q < kMaxQueues; ++q) {
      CsView c;
      if (!csView(s, q, c)) continue;
      const uint32_t req = c.in->req, ack = c.out->ack;
      if (!((req ^ ack) & kHkCsTilerOom)) continue;
      const uint64_t heapVa = hkOut64(c.out, kHkCsOutHeapAddress);
      const uint32_t vtStart = hkOut32(c.out, kHkCsOutHeapVtStart), vtEnd = hkOut32(c.out, kHkCsOutHeapVtEnd), fragEnd = hkOut32(c.out, kHkCsOutHeapFragEnd);
      Heap *heap = nullptr;
      for (unsigned i = 0; i < kMaxHeaps && !heap; ++i)
        if (gHeap[i].used && gHeap[i].ctx == g->ctx && gHeap[i].ctxVa == heapVa) heap = &gHeap[i];
      if (!heap || fragEnd > vtEnd || vtEnd >= vtStart) {
        // Panthor: -EINVAL, the queue is marked fatal and the request is not answered. Here it is only reported (once per request).
        if (refusedAck[slot][q] != (ack | 1u)) {
          refusedAck[slot][q] = ack | 1u;
          ++gHkOomStat.refused;
          if (shown++ < 48)
            printf("mali: tiler OOM [%s]: group %u CSG %u CS %u heap %#llx (%s), vt start %u vt end %u frag end %u: NOT answered (Panthor: invalid, queue fatal)\n", when, g->id,
                   slot, q, static_cast<unsigned long long>(heapVa), heap ? "known" : "no such heap", vtStart, vtEnd, fragEnd);
        }
        continue;
      }
      ++gHkOomStat.events;
      const uint64_t chunk = hkHeapGrow(*heap);
      if (chunk) ++gHkOomStat.grown; else ++gHkOomStat.noMemory;
      c.in->heapStart = chunk;
      c.in->heapEnd = chunk;
      c.in->req = (req & ~kHkCsTilerOom) | (ack & kHkCsTilerOom);   // panthor_fw_update_reqs(cs_iface, req, ack, CS_TILER_OOM)
      s.in->doorbellReq = (s.in->doorbellReq & ~(1u << q)) | ((~s.out->doorbellAck) & (1u << q));   // panthor_fw_toggle_reqs(csg, doorbell_req, doorbell_ack, BIT(cs))
      __asm__ volatile("dsb sy" ::: "memory");
      ringGlobalDoorbell(slot);   // panthor_fw_ring_csg_doorbells(ptdev, BIT(csg_id))
      if (shown++ < 48)
        printf("mali: tiler OOM [%s]: group %u CSG %u CS %u heap %#llx: vt start %u vt end %u frag end %u (render passes in flight %u, pending fragments %u) -> %s %#llx, now %u of %u chunks\n",
               when, g->id, slot, q, static_cast<unsigned long long>(heapVa), vtStart, vtEnd, fragEnd, vtStart - fragEnd, vtEnd - fragEnd,
               chunk ? "new chunk" : "no memory (heap start/end 0)", static_cast<unsigned long long>(chunk), heap->chunkCount, heap->maxChunks);
    }
  }
}

// ---- M3a self-test
''')

rep('bool m3b();               // the self-test through the user client\'s own entry point\n', r'''// HakiOS patch 2 (v30, item 12): boot-arg mali-oom=1 answers tiler OOM requests from a thread call every 2 ms (Ken-u/Mali's mali-sample
// pattern; the driver has no interrupts and the user side polls its syncobjs without calling the kernel while it waits).
thread_call_t gHkOomCall;
void hkOomTick(thread_call_param_t, thread_call_param_t) {
  if (gLock) {
    IOLockLock(gLock);
    hkOomService("poll");
    IOLockUnlock(gLock);
  }
  uint64_t deadline;
  clock_interval_to_deadline(2, NSEC_PER_MSEC, &deadline);
  thread_call_enter_delayed(gHkOomCall, deadline);
}
void hkOomStart() {
  if (!hkOomEnabled() || gHkOomCall || !gLock) return;
  gHkOomCall = thread_call_allocate(hkOomTick, nullptr);
  if (!gHkOomCall) { printf("mali: mali-oom=1: no thread call, tiler OOM requests stay unanswered\n"); return; }
  uint64_t deadline;
  clock_interval_to_deadline(2, NSEC_PER_MSEC, &deadline);
  thread_call_enter_delayed(gHkOomCall, deadline);
  printf("mali: mali-oom=1: tiler OOM requests are answered as Panthor does, looked for every 2 ms (HakiOS patch 2, v30)\n");
}

bool m3b();               // the self-test through the user client's own entry point
''')
rep('''        if (gLevel == 7) m3b();
        serviceRegister();
''', '''        if (gLevel == 7) m3b();
        serviceRegister();
        hkOomStart();   // HakiOS patch 2 (v30): only with boot-arg mali-oom=1
''')

# v30 (reviewer v30 review finding 5): ctxMapKernelBo left the chunk mapped when the MMU flush failed; the caller then released the pages.
rep('''    if (!ptMap(c.pt, va + off, bo->pages[off >> 12], leaf)) { vmUnmap(c.pt, va, off); return false; }
  return ctxFlush(c);
}''', '''    if (!ptMap(c.pt, va + off, bo->pages[off >> 12], leaf)) { vmUnmap(c.pt, va, off); return false; }
  if (!ctxFlush(c)) { vmUnmap(c.pt, va, bo->size); return false; }   // HakiOS patch 2 (v30): do not leave released pages mapped
  return true;
}''')

# v81b: ring markers around the first GPU register accesses (early hang after ACTIVE_SLEEP_CONTROL: where does it die?)
rep('''  gGpu = reinterpret_cast<volatile uint32_t *>(ml_io_map(kGpuPhys, kGpuMapSize));
''', '''  mt6897_gpu_mark("mali: mapping the GPU registers");
  gGpu = reinterpret_cast<volatile uint32_t *>(ml_io_map(kGpuPhys, kGpuMapSize));
  mt6897_gpu_mark("mali: GPU registers mapped");
''')
rep('''  identify();
  if (!softReset()) return;
''', '''  mt6897_gpu_mark("mali: first GPU read (identify) next");
  identify();
  mt6897_gpu_mark("mali: identify done, soft reset next");
  if (!softReset()) return;
  mt6897_gpu_mark("mali: soft reset done");
''')
rep('extern "C" bool mt6897_gpu_power_on(void);   // HakiOS MT6897: package/Mt6897GpuPower.cpp\n',
    'extern "C" bool mt6897_gpu_power_on(void);   // HakiOS MT6897: package/Mt6897GpuPower.cpp\n'
    'extern "C" void mt6897_gpu_mark(const char *what);   // v81b: ring marker (Mt6897GpuPower.cpp)\n')

open(dst, 'w').write(t)
print('patched', dst)
