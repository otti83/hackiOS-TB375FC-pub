// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS v24: MT6897 GPU power-on through GPUEB (stage 1 of notes/gpu/mali-reuse-analysis.md §5.4): the MT6897-specific glue that
// replaces Ken-u/Mali Mali.cpp's RK3588 powerDomainOn()/setClocks() (PMU/CRU). Own code, permitted by the GPU rule (only the
// MT6897 power/clock/IOMMU/firmware glue may be ours) and recorded in docs/DRIVER_PROVENANCE.md.
// Facts (no code copied; GPL sources read only) from notes/gpu/gpueb-ipi-wire.md, which derives them from the device's own
// modules (gpueb.ko, mtk-mbox.ko, mtk_gpufreq_wrapper.ko, mtk_gpufreq_mt6897.ko) and the device DT:
//   - mbox0 SRAM 0x13c2fd80 (slots of 4 B), send status 0x13c62000, set 0x13c62004, clr 0x13c62074, recv status 0x13c62078.
//   - IPI_ID_GPUFREQ = pin 1 (bit 0x2): send slot 0x13c2fd90 (8 words), receive slot 0x13c2fe68 (8 words).
//   - Message (32 B, no header): {magic, cmd, target, pad, payload at +0x10}. magic = GPUEB GPR[13] 0x13c2fd50 (written by the
//     boot chain; Android's wrapper reads it once and zeroes it). CMD_INIT_SHARED_MEM = 0 {u64 base, u32 size},
//     CMD_POWER_CONTROL = 6 {u32 on}; the power reply's word 4 is an int, >= 0 = success.
//   - MEM_ID_GPUFREQ = 0x7fe70000 + 0x4000 (device DT gpueb_mem_addr 0x7fe70000, gpueb-mem-table[1] = 0x4000; below 4 GiB,
//     outside the XNU memory window 0x10007c000..).
//   - Power status: SPM_XPU_PWR_STATUS 0x1c001fc0 bit1 = MFG0 (GPUEB lives in MFG0), MFG_RPC_PWR_CON_STATUS 0x13f91200 bit1 =
//     MFG1 (the GPU top), MFG1_PWR_CON 0x13f91070.
// Safety: nothing is written unless MFG0 is on and magic is non-zero; the GPU (0x13000000) is read only when MFG1 reads on; every
// wait is time-bounded; the mbox IRQ (SPI 588) is never enabled; only bit 1 of the receive status is cleared. At the end the GPU
// is powered off again (hgpu-keep=1 keeps it on). Boot argument: hgpu=1 (absent/0: nothing runs).
// HakiOS v33 (own, notes/gpu/v33-build.md §GPU clock): boot-arg hgpu-mhz=M (absent/0: nothing changes) - after a successful power-on for
//   Mali, the GPU OPP the way Android's DVFS sets it: mtk_gpufreq_wrapper.ko gpufreq_commit (+0x1afc) sends CMD_COMMIT = 8
//   {magic, 8, target, 0, oppidx, 0, 0, 0} and succeeds when the reply's word 4 (return_value) is 0; target TARGET_DEFAULT becomes
//   TARGET_GPU = 1 because the device DT's gpufreq-wrapper has dual-buck = <0> (+0x1b28..+0x1b60). The table comes from
//   gpufreq_get_freq_by_idx (+0xf90): CMD_GET_FREQ_BY_IDX = 1 {magic, 1, 1, 0, oppidx, ...}, reply word 4 = the frequency in kHz. The number
//   of OPPs is the shared status's opp_num_gpu (+0x0c; gpufreq_v2.h struct gpufreq_shared_status, whose +0xc4 power_control and +0xd0
//   shader_present match what v24..v32 read). The fastest OPP at or below M MHz is committed (the table is assumed descending, as
//   MediaTek's are: the scan takes the highest frequency <= M wherever it is). Before and after, the shared status' cur_oppidx_gpu (+0x04),
//   cur_fgpu (+0x44), cur_fmeter_fgpu (+0x54), cur_vgpu (+0x5c), cur_ceiling/floor (+0xac/+0xb0) and dvfs_state (+0xcc) are printed.
//   Any failure only logs and leaves the GPU on at the clock it has. Mali's own clock probe line (mali_start, after this) shows the result.
// HakiOS v34 (own, notes/gpu/v34-build.md): the v33 run read dvfs_state 0x20 = DVFS_SLEEP (gpufreq_v2.h) with cur_fgpu 26000 kHz, i.e. the
//   GPU MUX on its 26 MHz sub parent: gpufreq_mt6897.c __gpufreq_active_sleep_control(ON) is what switches the MUXes to the PLL and clears
//   DVFS_SLEEP, and __gpufreq_generic_commit_gpu skips (returns success, does nothing) while DVFS_SLEEP is set. So before the COMMIT, when
//   dvfs_state has DVFS_SLEEP and the shared status' active_sleep_control (+0xc8) is non-zero, CMD_ACTIVE_SLEEP_CONTROL = 7
//   {magic, 7, 0, 0, 1 (GPU_PWR_ON), 0, 0, 0} is sent exactly as the device's wrapper gpufreq_active_sleep_control (+0x1968: it sends only
//   when +0xc8 != 0; success = reply word 4 >= 0, the active count). The GPU then stays active (no IDLE is ever sent). hgpu-active=0 leaves
//   it out. CMD_UPDATE_DEBUG_OPP_INFO = 11 {magic, 11, 0...} (wrapper +0x2608; GPUEB measures the clock: cur_con1_fgpu +0x4c, fmeter +0x54,
//   regulator vgpu +0x6c) is sent before and after so the log shows the real clock, not only the requested one. After each step the shared
//   status is polled every 10 ms for up to 300 ms and every change of (cur_oppidx_gpu, cur_fgpu, fmeter, dvfs_state) is logged, so Mali is
//   not started in the middle of a transition. The OPP table is read without one line per OPP (v33 printed 65); the target is set by the menu.
//   reviewer v34 review (all "nothing is changed" paths only log; the GPU keeps running at the clock it has):
//   - every reply must echo the command in word 1 (a late reply is refused); no clock change without the "measured before" measurement;
//   - in DVFS_SLEEP with hgpu-active=0 or active_sleep_control 0: no ACTIVE and no COMMIT (GPUEB would skip the COMMIT anyway);
//   - before ACTIVE: con1_fgpu (PLL setting) must not exceed the table frequency of cur_oppidx_gpu by more than 2 % (0 = not reported: log);
//   - after ACTIVE: the watch must settle with DVFS_SLEEP clear, and fmeter must be within 10 % of con1_fgpu, else no COMMIT;
//   - no COMMIT when the picked OPP is the current one (hgpu-mhz=265 = ACTIVE only).
#include <IOKit/IOLib.h>
#include <pexpert/pexpert.h>
#include <mach/vm_types.h>
#include <kern/clock.h>

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);

extern "C" {volatile int32_t mt6897_gpu_stats[8];}   // [0] stage reached, [1] result (1 = GPU_ID read), [2] magic seen, [3] power reply,
                                                       // [4] COMMIT reply, [5] committed kHz, [6] v34 ACTIVE_SLEEP_CONTROL reply

namespace {

constexpr uint32_t SPM_PHYS = 0x1c001000, MFGRPC_PHYS = 0x13f91000, GPUEB_GPR_PHYS = 0x13c2f000, MBOX_REG_PHYS = 0x13c62000,
                   SHMEM_PHYS = 0x7fe70000, SHMEM_SIZE = 0x4000, GPU_PHYS = 0x13000000;
constexpr uint32_t SPM_XPU_PWR_STATUS = 0xfc0, MFG_RPC_PWR_STATUS = 0x200, MFG1_PWR_CON = 0x070;
constexpr uint32_t GPR13 = 0xd50, SEND_SLOT = 0xd90, RECV_SLOT = 0xe68;   // offsets in the 0x13c2f000 page
constexpr uint32_t MB_SEND = 0x00, MB_SET = 0x04, MB_CLR = 0x74, MB_RECV = 0x78, PIN_BIT = 1u << 1;
constexpr uint32_t CMD_INIT_SHARED_MEM = 0, CMD_POWER_CONTROL = 6, CMD_FIX_TARGET_OPPIDX = 13;

volatile uint32_t *spm, *rpc, *gpr, *mbox, *shmem, *gpu;

// v81b: ring markers for the window after ACTIVE_SLEEP_CONTROL (3 early hangs in about 40 boots stopped there): a line before each MMIO / shared-memory step,
// so the last line of a hung boot names the access it died in. Capped at 400 lines per boot.
volatile uint32_t gMkCount;
#define MK(...) do { if (__atomic_add_fetch(&gMkCount, 1u, __ATOMIC_RELAXED) <= 400) {IOLog("K-gpu: mk " __VA_ARGS__); } } while (0)
inline uint32_t rd(volatile uint32_t *b, uint32_t off) {return b[off / 4];}
inline void wr(volatile uint32_t *b, uint32_t off, uint32_t v) {b[off / 4] = v; __builtin_arm_dsb(0xf);}

uint64_t now_us() {
    uint64_t abs = mach_absolute_time(), ns = 0;
    absolutetime_to_nanoseconds(abs, &ns);
    return ns / 1000;
}

void status(const char *when) {
    const uint32_t s = rd(spm, SPM_XPU_PWR_STATUS), r = rd(rpc, MFG_RPC_PWR_STATUS), c = rd(rpc, MFG1_PWR_CON);
    IOLog("K-gpu: %s: SPM_XPU_PWR_STATUS %08x (MFG0 %u) MFG_RPC_PWR_STATUS %08x (MFG1 %u) MFG1_PWR_CON %08x\n", when, s, (s >> 1) & 1,
          r, (r >> 1) & 1, c);
}

// One IPI round trip on pin 1. Returns 0 and fills reply[8], or a negative step number on a timeout.
int send(const uint32_t msg[8], uint32_t reply[8], uint32_t timeout_ms, bool quiet = false) {
    uint64_t t0 = now_us();
    while (rd(mbox, MB_SEND) & PIN_BIT) {
        if (now_us() - t0 > 100000) {IOLog("K-gpu: send status bit stays set (%08x)\n", rd(mbox, MB_SEND)); return -1;}
        IODelay(50);
    }
    if (rd(mbox, MB_RECV) & PIN_BIT) {   // a stale reply: clear it first so the poll below sees ours
        IOLog("K-gpu: stale receive bit (recv %08x), cleared\n", rd(mbox, MB_RECV));
        wr(mbox, MB_CLR, PIN_BIT);
    }
    for (uint32_t i = 0; i < 8; i++) gpr[(SEND_SLOT + 4 * i) / 4] = msg[i];
    __builtin_arm_dsb(0xf);
    wr(mbox, MB_SET, PIN_BIT);
    t0 = now_us();
    while (!(rd(mbox, MB_RECV) & PIN_BIT)) {
        if (now_us() - t0 > 1000ull * timeout_ms) {
            IOLog("K-gpu: no reply within %u ms (send %08x recv %08x)\n", timeout_ms, rd(mbox, MB_SEND), rd(mbox, MB_RECV));
            return -2;
        }
        IODelay(100);
    }
    const uint32_t us = (uint32_t)(now_us() - t0);
    wr(mbox, MB_CLR, PIN_BIT);
    for (uint32_t i = 0; i < 8; i++) reply[i] = gpr[(RECV_SLOT + 4 * i) / 4];
    if (!quiet)
        IOLog("K-gpu: cmd %u reply after %u us: %08x %08x %08x %08x %08x %08x %08x %08x\n", msg[1], us, reply[0], reply[1], reply[2],
          reply[3], reply[4], reply[5], reply[6], reply[7]);
    // v34 (reviewer review 3): the reply echoes the command in word 1 (v33 log: cmd 0, 1 and 6). Another value is a late reply to an
    // earlier command (e.g. a timed-out cmd 11 whose word 4 = 0 would read as success): refused.
    if (reply[1] != msg[1]) {
        IOLog("K-gpu: cmd %u: reply word 1 is %u, not the command: refused (late reply?)\n", msg[1], reply[1]);
        return -3;
    }
    return 0;
}

void read_gpu() {
    gpu = (volatile uint32_t *)ml_io_map(GPU_PHYS, 0x4000);
    if (!gpu) {IOLog("K-gpu: ml_io_map(GPU) failed\n"); return;}
    const uint32_t id = rd(gpu, 0x000);
    IOLog("K-gpu: GPU_ID %08x (arch %u.%u.%u product %u.%u)\n", id, id >> 28, (id >> 24) & 15, (id >> 20) & 15, (id >> 16) & 15,
          (id >> 12) & 15);
    IOLog("K-gpu: L2_FEATURES %08x CORE_FEATURES %08x TILER_FEATURES %08x MEM_FEATURES %08x MMU_FEATURES %08x AS_PRESENT %08x CSF_ID %08x\n",
          rd(gpu, 0x004), rd(gpu, 0x008), rd(gpu, 0x00c), rd(gpu, 0x010), rd(gpu, 0x014), rd(gpu, 0x018), rd(gpu, 0x01c));
    IOLog("K-gpu: GPU_STATUS %08x SHADER_PRESENT %08x%08x TILER_PRESENT %08x L2_PRESENT %08x COHERENCY_FEATURES %08x\n",
          rd(gpu, 0x034), rd(gpu, 0x104), rd(gpu, 0x100), rd(gpu, 0x110), rd(gpu, 0x120), rd(gpu, 0x300));
    mt6897_gpu_stats[1] = 1;
}

uint32_t magic_saved;
bool powered_on;
bool run(unsigned mode, unsigned keep);

// v33: the shared status fields that say which OPP the GPU runs at (offsets: see the header).
void opp_status(const char *when) {
    MK("opp_status %s: shmem reads\n", when);
    IOLog("K-gpu: opp %s: cur_oppidx_gpu %d opp_num_gpu %d cur_fgpu %u kHz fmeter %u kHz vgpu %u ceiling %u floor %u dvfs_state %#x\n", when,
          (int32_t)rd(shmem, 0x04), (int32_t)rd(shmem, 0x0c), rd(shmem, 0x44), rd(shmem, 0x54), rd(shmem, 0x5c), rd(shmem, 0xac), rd(shmem, 0xb0),
          rd(shmem, 0xcc));
    // v34: power_count (+0x1c), active_count (+0x2c), con1 (PLL) frequency (+0x4c), regulator vgpu (+0x6c; reviewer review 1: +0x68 is
    // cur_vsram_stack, the vendor module writes cur_regulator_vgpu at +0x6c in __gpufreq_update_debug_opp_info +0x5594), active_sleep_control (+0xc8)
    IOLog("K-gpu: opp %s: power_count %d active_count %d con1_fgpu %u kHz regulator_vgpu %u active_sleep_control %u\n", when,
          (int32_t)rd(shmem, 0x1c), (int32_t)rd(shmem, 0x2c), rd(shmem, 0x4c), rd(shmem, 0x6c), rd(shmem, 0xc8));
}

constexpr uint32_t DVFS_SLEEP = 1u << 5;   // gpufreq_v2.h enum gpufreq_dvfs_state

// v34: poll the shared status every 10 ms for up to max_ms; log every change of (oppidx, fgpu, fmeter, dvfs_state). The wanted state:
// DVFS_SLEEP clear, and with pick >= 0 also cur_oppidx_gpu == pick and cur_fgpu == pick_khz; true once it has held for 5 samples (50 ms).
bool watch(const char *what, uint32_t max_ms, int32_t pick, uint32_t pick_khz) {
    uint32_t last[4] = {~0u, ~0u, ~0u, ~0u}, held = 0;
    const uint64_t t0 = now_us();
    for (uint32_t ms = 0; ms <= max_ms; ms += 10) {
        MK("watch %s +%u ms: shmem sample\n", what, ms);
        const uint32_t cur[4] = {rd(shmem, 0x04), rd(shmem, 0x44), rd(shmem, 0x54), rd(shmem, 0xcc)};
        if (cur[0] != last[0] || cur[1] != last[1] || cur[2] != last[2] || cur[3] != last[3]) {
            IOLog("K-gpu: opp watch %s +%u us: cur_oppidx_gpu %d cur_fgpu %u kHz fmeter %u kHz dvfs_state %#x\n", what,
                  (uint32_t)(now_us() - t0), (int32_t)cur[0], cur[1], cur[2], cur[3]);
            for (int i = 0; i < 4; i++) last[i] = cur[i];
            held = 0;
        }
        if (!(cur[3] & DVFS_SLEEP) && (pick < 0 || ((int32_t)cur[0] == pick && cur[1] == pick_khz))) {
            if (++held >= 5) {IOLog("K-gpu: opp watch %s: settled after %u us\n", what, (uint32_t)(now_us() - t0)); return true;}
        } else {
            held = 0;
        }
        IODelay(10000);
    }
    IOLog("K-gpu: opp watch %s: NOT settled within %u ms\n", what, max_ms);
    return false;
}

// v34: CMD_UPDATE_DEBUG_OPP_INFO: GPUEB writes its measured clock (fmeter), PLL setting and regulator voltage into the shared status.
bool measure(uint32_t magic, const char *when) {
    uint32_t reply[8] = {0};
    const uint32_t q[8] = {magic, 11, 0, 0, 0, 0, 0, 0};
    MK("measure %s: cmd 11 (mailbox) next\n", when);
    if (send(q, reply, 500)) {IOLog("K-gpu: opp: UPDATE_DEBUG_OPP_INFO (%s) failed\n", when); return false;}
    IODelay(1000);
    opp_status(when);
    return true;
}

uint32_t opp_khz[128];   // v34: the OPP table as GPUEB answered it (GET_FREQ_BY_IDX)
volatile bool gFixed, gFixTried;   // v74: gFixTried = a FIX was sent (even without a good reply); gFixed = it succeeded
volatile int32_t gFixIdx;
uint32_t gVgpuPre;   // v72: cur_vgpu (+0x5c) as it was just before the COMMIT (the boot OPP's voltage)

// v33: hgpu-mhz=M: commit the fastest OPP at or below M MHz (CMD_COMMIT, TARGET_GPU). Only after a successful power-on; never fatal.
void set_clock(uint32_t magic) {
    unsigned mhz = 0;
    if (!PE_parse_boot_argn("hgpu-mhz", &mhz, sizeof mhz) || !mhz) return;
    constexpr uint32_t CMD_GET_FREQ_BY_IDX = 1, CMD_COMMIT = 8, TARGET_GPU = 1;
    constexpr uint32_t CMD_ACTIVE_SLEEP_CONTROL = 7;
    opp_status("before");
    const int32_t n = (int32_t)rd(shmem, 0x0c);
    if (n <= 0 || n > 128) {IOLog("K-gpu: opp: opp_num_gpu %d is not usable: the clock is left as it is\n", n); return;}
    int32_t pick = -1;
    uint32_t pick_khz = 0, first_khz = 0, last_khz = 0, reply[8] = {0};
    for (int32_t i = 0; i < n; i++) {
        const uint32_t q[8] = {magic, CMD_GET_FREQ_BY_IDX, TARGET_GPU, 0, (uint32_t)i, 0, 0, 0};
        if (send(q, reply, 500, i != 0)) {IOLog("K-gpu: opp: GET_FREQ_BY_IDX(%d) failed: the clock is left as it is\n", i); return;}
        const uint32_t khz = reply[4];
        opp_khz[i] = khz;
        if (!i) first_khz = khz;
        last_khz = khz;
        if (khz && khz <= mhz * 1000u && khz > pick_khz) {pick = i; pick_khz = khz;}
    }
    IOLog("K-gpu: opp table: %d OPPs, OPP 0 %u kHz .. OPP %d %u kHz; sign-off OPP 16 %u, 36 %u, 52 %u kHz\n", n, first_khz, n - 1, last_khz,
          n > 16 ? opp_khz[16] : 0, n > 36 ? opp_khz[36] : 0, n > 52 ? opp_khz[52] : 0);   // v46
    if (pick < 0) {IOLog("K-gpu: opp: no OPP at or below %u MHz: the clock is left as it is\n", mhz); return;}
    // reviewer v34 review 3: without a good measurement nothing is changed.
    if (!measure(magic, "measured before")) {IOLog("K-gpu: opp: no measurement: the clock is left as it is\n"); return;}
    // v34: out of DVFS_SLEEP first (the MUX to the PLL), as the wrapper's gpufreq_active_sleep_control(GPU_PWR_ON) does.
    unsigned active = 1;
    PE_parse_boot_argn("hgpu-active", &active, sizeof active);
    const uint32_t dvfs = rd(shmem, 0xcc), asc = rd(shmem, 0xc8);
    if (!(dvfs & DVFS_SLEEP)) {
        IOLog("K-gpu: opp: dvfs_state %#x has no DVFS_SLEEP: no ACTIVE_SLEEP_CONTROL needed\n", dvfs);
    } else if (!active || !asc) {   // reviewer v34 review 2: GPUEB skips a COMMIT in DVFS_SLEEP, so none is sent
        IOLog("K-gpu: opp: dvfs_state %#x (DVFS_SLEEP), %s: ACTIVE_SLEEP_CONTROL not sent, no COMMIT, the clock is left as it is\n", dvfs,
              !active ? "hgpu-active=0" : "active_sleep_control is 0 (the wrapper would not send it either)");
        return;
    } else {
        // reviewer v34 review 2: the MUX must not go to a PLL set faster than the current OPP (whose voltage is applied): con1_fgpu (the PLL
        // setting) at most 2 % above the table frequency of cur_oppidx_gpu. con1_fgpu 0 (not reported) only logs.
        const int32_t cur = (int32_t)rd(shmem, 0x04);
        const uint32_t con1 = rd(shmem, 0x4c);
        if (cur < 0 || cur >= n) {IOLog("K-gpu: opp: cur_oppidx_gpu %d is outside the table: no ACTIVE, no COMMIT\n", cur); return;}
        if (!con1) {
            IOLog("K-gpu: opp: con1_fgpu is 0 (PLL setting not reported): the PLL check before ACTIVE is skipped\n");
        } else if ((uint64_t)con1 * 100 > (uint64_t)opp_khz[cur] * 102) {
            IOLog("K-gpu: opp: con1_fgpu %u kHz is more than 2 %% above OPP %d (%u kHz): no ACTIVE, no COMMIT\n", con1, cur, opp_khz[cur]);
            return;
        }
        const uint32_t a[8] = {magic, CMD_ACTIVE_SLEEP_CONTROL, 0, 0, 1, 0, 0, 0};
        MK("ACTIVE_SLEEP_CONTROL: mailbox send next\n");
        if (send(a, reply, 2000)) {IOLog("K-gpu: opp: ACTIVE_SLEEP_CONTROL(on) without a valid reply: no COMMIT, the clock is left as it is\n"); return;}
        IOLog("K-gpu: opp: ACTIVE_SLEEP_CONTROL(on) result %d (%s)\n", (int32_t)reply[4], (int32_t)reply[4] >= 0 ? "ok, active count" : "FAILED");
        mt6897_gpu_stats[6] = (int32_t)reply[4];
        if ((int32_t)reply[4] < 0) {IOLog("K-gpu: opp: no COMMIT, the clock is left as it is\n"); return;}
        MK("ACTIVE reply handled: watch next\n");
        if (!watch("active", 300, -1, 0)) {IOLog("K-gpu: opp: still DVFS_SLEEP / not settled after ACTIVE: no COMMIT\n"); return;}
        MK("watch active done\n");
        if (!measure(magic, "measured active")) {IOLog("K-gpu: opp: no measurement after ACTIVE: no COMMIT\n"); return;}
        const uint32_t d2 = rd(shmem, 0xcc), fm = rd(shmem, 0x54), c1 = rd(shmem, 0x4c);
        if (d2 & DVFS_SLEEP) {IOLog("K-gpu: opp: dvfs_state %#x still has DVFS_SLEEP: no COMMIT\n", d2); return;}
        if (!c1 || (uint64_t)fm * 10 < (uint64_t)c1 * 9 || (uint64_t)fm * 10 > (uint64_t)c1 * 11) {
            IOLog("K-gpu: opp: fmeter %u kHz is not within 10 %% of con1_fgpu %u kHz after ACTIVE: no COMMIT\n", fm, c1);
            return;
        }
        IOLog("K-gpu: opp: active, fmeter %u kHz matches the PLL setting %u kHz\n", fm, c1);
    }
    if ((int32_t)rd(shmem, 0x04) == pick) {   // e.g. hgpu-mhz=265: ACTIVE only
        IOLog("K-gpu: opp: OPP %d is the current one: no COMMIT\n", pick);
        return;
    }
    IOLog("K-gpu: opp: committing OPP %d (%u kHz) for hgpu-mhz=%u\n", pick, pick_khz, mhz);
    gVgpuPre = rd(shmem, 0x5c);
    const uint32_t c[8] = {magic, CMD_COMMIT, TARGET_GPU, 0, (uint32_t)pick, 0, 0, 0};
    if (send(c, reply, 2000)) {IOLog("K-gpu: opp: COMMIT sent, no reply\n"); return;}
    IOLog("K-gpu: opp: COMMIT result %d (%s)\n", (int32_t)reply[4], reply[4] == 0 ? "ok" : "FAILED");
    mt6897_gpu_stats[4] = (int32_t)reply[4];
    mt6897_gpu_stats[5] = (int32_t)pick_khz;
    MK("COMMIT handled: watch next\n");
    watch("commit", 300, pick, pick_khz);   // reviewer v33 review: Mali is not started in the middle of a transition
    opp_status("after");
    measure(magic, "measured after");
    // v74 (hgfix=1): GPUEB's own governor drops the GPU back to the lowest OPP within seconds when nobody feeds it a load (v73g: cur_oppidx 36 -> 64
    // at tick 2, PLLs and cycle counter back at 265 MHz). Android's /proc/gpufreqv2/fix_target_opp_index sends CMD_FIX_TARGET_OPPIDX = 13
    // {magic, 13, target, 0, oppidx} (wrapper gpufreq_fix_target_oppidx +0x29a0: target 0 -> 1 = GPU for a single buck, the message layout of CMD_COMMIT,
    // success = the reply's word 4 == 0). Only after a good COMMIT whose OPP is the current one, not in DVFS_SLEEP.
    unsigned fix = 1;   // v75b: on by default (proven in v74g); hgfix=0 turns it off
    PE_parse_boot_argn("hgfix", &fix, sizeof fix);
    if (fix) {
        if (mt6897_gpu_stats[4] != 0 || (int32_t)rd(shmem, 0x04) != pick || rd(shmem, 0x44) != pick_khz || (rd(shmem, 0xcc) & DVFS_SLEEP)) {
            IOLog("K-gpu: fix: not sent: COMMIT result %d, cur_oppidx %d (want %d), cur_fgpu %u (want %u), dvfs_state %#x\n", mt6897_gpu_stats[4],
                  (int32_t)rd(shmem, 0x04), pick, rd(shmem, 0x44), pick_khz, rd(shmem, 0xcc));
            return;
        }
        const uint32_t f[8] = {magic, CMD_FIX_TARGET_OPPIDX, TARGET_GPU, 0, (uint32_t)pick, 0, 0, 0};
        gFixTried = true;   // before the send: the thermal fallback must hold the slowest OPP even if the reply is lost
        if (send(f, reply, 2000)) {IOLog("K-gpu: fix: FIX_TARGET_OPPIDX sent, no reply\n"); return;}
        IOLog("K-gpu: fix: FIX_TARGET_OPPIDX(%d) result %d (%s)\n", pick, (int32_t)reply[4], reply[4] == 0 ? "ok" : "FAILED");
        if (reply[4] == 0) { gFixed = true; gFixIdx = pick; }
        MK("FIX handled: watch next\n");
        watch("fix", 300, pick, pick_khz);
        opp_status("after fix");
        measure(magic, "measured fixed");
    }
}


bool run(unsigned mode, unsigned keep) {
    if (powered_on) return true;   // a second caller (hgpu=1 with keep, then Mali) finds the GPU on already
    if (mt6897_gpu_stats[0] && !magic_saved) return false;   // an earlier run stopped early: do not retry blindly
    mt6897_gpu_stats[0] = 1;
    if (!spm) spm = (volatile uint32_t *)ml_io_map(SPM_PHYS, 0x1000);
    if (!rpc) rpc = (volatile uint32_t *)ml_io_map(MFGRPC_PHYS, 0x1000);
    if (!gpr) gpr = (volatile uint32_t *)ml_io_map(GPUEB_GPR_PHYS, 0x1000);
    if (!mbox) mbox = (volatile uint32_t *)ml_io_map(MBOX_REG_PHYS, 0x1000);
    if (!spm || !rpc || !gpr || !mbox) {IOLog("K-gpu: ml_io_map failed\n"); return false;}
    IOLog("K-gpu: HakiOS v26 MT6897 GPU power %s (GPUEB IPI pin 1; keep %u)\n", mode == 1 ? "probe" : "on for Mali", keep);
    // Review (reviewer 2026-12-01) #3: only the SPM registers are known always-on; MFG_RPC is read after MFG0 is proven on (1st and
    // 2nd status), and SPM_MFG0_PWR_CON 0x1c001f00 must not show SRAM_PDN (bit 8) / SRAM ack (bit 12) set (a wrong guess of
    // that layout only stops early).
    const uint32_t s0 = rd(spm, SPM_XPU_PWR_STATUS), s0b = rd(spm, SPM_XPU_PWR_STATUS + 4), m0con = rd(spm, 0xf00);
    IOLog("K-gpu: SPM_XPU_PWR_STATUS %08x 2ND %08x SPM_MFG0_PWR_CON %08x\n", s0, s0b, m0con);
    mt6897_gpu_stats[0] = 2;
    if (!((s0 >> 1) & 1) || !((s0b >> 1) & 1) || (m0con & ((1u << 8) | (1u << 12)))) {
        IOLog("K-gpu: MFG0 (GPUEB) is not fully on: stop, nothing written\n");
        return false;
    }
    status("before");
    const uint32_t r0 = rd(rpc, MFG_RPC_PWR_STATUS);
    if ((r0 >> 1) & 1) IOLog("K-gpu: MFG1 already on before any IPI\n");
    const uint32_t magic = magic_saved ? magic_saved : rd(gpr, GPR13);
    IOLog("K-gpu: GPR13 magic %08x; mbox send %08x recv %08x\n", magic, rd(mbox, MB_SEND), rd(mbox, MB_RECV));
    mt6897_gpu_stats[2] = magic != 0;
    if (!magic) {IOLog("K-gpu: magic is 0: stop, nothing written\n"); return false;}
    const bool need_init = !magic_saved;
    if (need_init) wr(gpr, GPR13, 0);   // as the wrapper's probe does
    magic_saved = magic;
    if (!shmem) shmem = (volatile uint32_t *)ml_io_map(SHMEM_PHYS, SHMEM_SIZE);
    if (!shmem) {IOLog("K-gpu: ml_io_map(shared memory) failed\n"); return false;}
    if (need_init) {for (uint32_t i = 0; i < SHMEM_SIZE / 4; i++) shmem[i] = 0; __builtin_arm_dsb(0xf);}
    mt6897_gpu_stats[0] = 3;

    uint32_t reply[8] = {0};
    const uint32_t init[8] = {magic, CMD_INIT_SHARED_MEM, 0, 0, SHMEM_PHYS, 0, SHMEM_SIZE, 0};
    if (need_init && send(init, reply, 2000)) {IOLog("K-gpu: INIT_SHARED_MEM failed: stop\n"); return false;}
    mt6897_gpu_stats[0] = 4;
    for (uint32_t i = 0; i < 100 && !rd(shmem, 0xc4); i++) IODelay(1000);   // review #4: GPUEB may fill the status after the ack
    IOLog("K-gpu: shared memory after INIT: +0 %08x +0x10 (opp_num) %08x +0xc4 (power_control) %08x +0xd0 (shader_present) %08x\n",
          rd(shmem, 0x0), rd(shmem, 0x10), rd(shmem, 0xc4), rd(shmem, 0xd0));
    if (!rd(shmem, 0xc4)) {IOLog("K-gpu: power_control is 0 (Android would not send power commands): stop\n"); status("end"); return false;}

    const uint32_t pon[8] = {magic, CMD_POWER_CONTROL, 0, 0, 1, 0, 0, 0};
    if (send(pon, reply, 2000)) {IOLog("K-gpu: POWER_CONTROL(on) failed\n"); status("after failed power on"); return false;}
    mt6897_gpu_stats[3] = (int32_t)reply[4];
    mt6897_gpu_stats[0] = 5;
    const bool on_ok = (int32_t)reply[4] >= 0;   // the wrapper's test: tbz bit 31 of reply word 4
    IOLog("K-gpu: POWER_CONTROL(on) result %d (%s)\n", (int32_t)reply[4], on_ok ? "ok" : "FAILED");
    status("after power on");
    // Review #2: the GPU is read only when MFG1 is fully up: 1st and 2nd status, bus protection released
    // (MFG_RPC_SLP_PROT_EN_STA 0x048 bits 19:16 and 3:0 clear), MFG1_PWR_CON with PWR_ACK/ACK_2ND (31/30) and RST_B (0) set and
    // ISO (1), CLK_DIS (4), SRAM_PDN (8), SRAM ack (12) clear.
    const uint32_t st = rd(rpc, MFG_RPC_PWR_STATUS), st2 = rd(rpc, MFG_RPC_PWR_STATUS + 4), prot = rd(rpc, 0x048),
                   con = rd(rpc, MFG1_PWR_CON);
    const bool con_ok = (con & 0xc0000001u) == 0xc0000001u && !(con & ((1u << 1) | (1u << 4) | (1u << 8) | (1u << 12)));
    const bool up = on_ok && ((st >> 1) & 1) && ((st2 >> 1) & 1) && !(prot & 0x000f000fu) && con_ok;
    IOLog("K-gpu: MFG1 gate: status %08x 2nd %08x SLP_PROT_EN_STA %08x PWR_CON %08x -> %s\n", st, st2, prot, con,
          up ? "up, reading the GPU" : "NOT up, the GPU is not read");
    if (up && mode == 1) read_gpu();
    if (up && (mode == 2 || keep)) {
        powered_on = true;
        IOLog("K-gpu: MFG1 up and kept on\n");
        if (mode == 2) {
            MK("set_clock next\n");
            set_clock(magic);   // v33: hgpu-mhz (Mali's power-on only)
            // v81b: GPUEB has just switched the MFG mux / PLL (ACTIVE, COMMIT, FIX). Before Mali's first GPU register read: 50 ms quiet, then the power
            // gate is read again (the same conditions as above) and logged; Mali is started even if the check fails (nothing here changes what ran before
            // except the delay), the log then says which one differed.
            MK("set_clock returned: 50 ms quiet\n");
            IODelay(50000);
            MK("MFG_RPC gate re-read\n");
            const uint32_t st3 = rd(rpc, MFG_RPC_PWR_STATUS), prot3 = rd(rpc, 0x048), con3 = rd(rpc, MFG1_PWR_CON);
            IOLog("K-gpu: before Mali: MFG status %08x SLP_PROT_EN_STA %08x PWR_CON %08x dvfs_state %#x%s\n", st3, prot3, con3, rd(shmem, 0xcc),
                  (((st3 >> 1) & 1) && !(prot3 & 0x000f000fu)) ? "" : " (GATE NOT UP)");
            MK("handing over to Mali\n");
        }
        return true;
    }

    if (!on_ok) {   // review #1: no OFF after a failed ON (the firmware's off path would touch an unpowered MFG1)
        IOLog("K-gpu: power on failed: no power off is sent\n");
    } else if (!keep) {
        const uint32_t poff[8] = {magic, CMD_POWER_CONTROL, 0, 0, 0, 0, 0, 0};
        if (!send(poff, reply, 2000)) IOLog("K-gpu: POWER_CONTROL(off) result %d\n", (int32_t)reply[4]);
        status("after power off");
    }
    mt6897_gpu_stats[0] = 6;
    IOLog("K-gpu: done (GPU_ID read %d)\n", mt6897_gpu_stats[1]);
    return up;
}

}  // namespace

extern "C" void mt6897_gpu_power_probe(void) {   // hgpu=1: the v24 diagnostic (GPU_ID, then off unless hgpu-keep=1)
    unsigned on = 0, keep = 0;
    if (!PE_parse_boot_argn("hgpu", &on, sizeof on) || !on) return;
    PE_parse_boot_argn("hgpu-keep", &keep, sizeof keep);
    run(1, keep);
}

// v72: may the MFG PLLs be raised to target_khz? Only with the GPU powered (MFG1 on), a good COMMIT of an OPP at or above target_khz, GPUEB's own
// status at that OPP (cur_oppidx, cur_fgpu, no DVFS_SLEEP, fmeter within 10 %), and its voltage (cur_vgpu, measured after the COMMIT) in place:
// strictly above the boot OPP's voltage (read just before the COMMIT) and 700..1200 mV.
extern "C" int mt6897_gpu_pll_ok(uint32_t target_khz, uint32_t *vgpu_out, char *why, uint32_t why_len) {   // v73: every refusal says why (why[] = the first failed condition with its values)
    auto no = [&](const char *fmt, uint32_t a, uint32_t b) { if (why) snprintf(why, why_len, fmt, a, b); return 0; };
    if (!powered_on || !shmem || !rpc || !magic_saved) return no("not powered_on/shmem/rpc/magic (%u %u)", powered_on, magic_saved != 0);
    const uint32_t rs = rd(rpc, MFG_RPC_PWR_STATUS);
    if (!((rs >> 1) & 1)) return no("MFG1 off: MFG_RPC_PWR_STATUS %#x (%u)", rs, 0);
    if (mt6897_gpu_stats[4] != 0 || (uint32_t)mt6897_gpu_stats[5] < target_khz || target_khz < 300000) return no("COMMIT result %d, committed %u kHz too low or failed", (uint32_t)mt6897_gpu_stats[4], (uint32_t)mt6897_gpu_stats[5]);
    const int32_t n = (int32_t)rd(shmem, 0x0c), cur = (int32_t)rd(shmem, 0x04);
    if (n <= 0 || n > 128 || cur < 0 || cur >= n) return no("cur_oppidx %d outside the table (%u OPPs)", (uint32_t)cur, (uint32_t)n);
    if (opp_khz[cur] != (uint32_t)mt6897_gpu_stats[5]) return no("cur_oppidx table kHz %u != committed %u", opp_khz[cur], (uint32_t)mt6897_gpu_stats[5]);
    const uint32_t fgpu = rd(shmem, 0x44), fm = rd(shmem, 0x54), v = rd(shmem, 0x5c), dvfs = rd(shmem, 0xcc);
    if (fgpu != opp_khz[cur]) return no("cur_fgpu %u != OPP table %u", fgpu, opp_khz[cur]);
    if (dvfs & DVFS_SLEEP) return no("dvfs_state %#x has DVFS_SLEEP (%u)", dvfs, 0);
    if ((uint64_t)fm * 10 < (uint64_t)fgpu * 9 || (uint64_t)fm * 10 > (uint64_t)fgpu * 11) return no("fmeter %u kHz not within 10 %% of cur_fgpu %u", fm, fgpu);
    if (v < 70000 || v > 120000) return no("cur_vgpu %u outside 70000..120000 (pre-COMMIT %u)", v, gVgpuPre);
    if (v <= gVgpuPre || gVgpuPre < 60000) return no("cur_vgpu %u not above the pre-COMMIT value %u (or that was < 60000)", v, gVgpuPre);
    if (vgpu_out) *vgpu_out = v;
    return 1;
}

// v74: the shared status as GPUEB keeps it (read only): cur_oppidx, cur_fgpu, fmeter, cur_vgpu, dvfs_state, ceiling, floor, fixed OPP (-1 = not fixed)
extern "C" int mt6897_gpu_opp_snapshot(int32_t out[8]) {
    if (!powered_on || !shmem) return 0;
    out[0] = (int32_t)rd(shmem, 0x04); out[1] = (int32_t)rd(shmem, 0x44); out[2] = (int32_t)rd(shmem, 0x54); out[3] = (int32_t)rd(shmem, 0x5c);
    out[4] = (int32_t)rd(shmem, 0xcc); out[5] = (int32_t)rd(shmem, 0xac); out[6] = (int32_t)rd(shmem, 0xb0); out[7] = gFixed ? gFixIdx : -1;
    return 1;
}

// v67: the thermal fallback of the LVTS guard: COMMIT of the last (slowest, boot) OPP, once. Only when the GPU was powered on here.
extern "C" void mt6897_gpu_boot_opp(void) {
    static volatile uint32_t once;
    if (!powered_on || !shmem || !magic_saved) return;
    if (__atomic_exchange_n(&once, 1u, __ATOMIC_ACQ_REL)) return;
    const int32_t n = (int32_t)rd(shmem, 0x0c);
    if (n <= 0 || n > 128) return;
    uint32_t reply[8] = {0};
    reply[4] = 0;
    if (gFixTried) {   // v74: the OPP is held by GPUEB: hold the slowest one instead (a COMMIT would be refused while fixed); the voltage follows the clock down inside GPUEB
        const uint32_t f[8] = {magic_saved, CMD_FIX_TARGET_OPPIDX, 1, 0, (uint32_t)(n - 1), 0, 0, 0};
        const int rf = send(f, reply, 2000);
        IOLog("K-gpu: thermal fallback: FIX_TARGET_OPPIDX(%d): %s (reply %d)\n", n - 1, rf ? "no reply" : "sent", (int32_t)reply[4]);
        if (!rf && reply[4] == 0) gFixIdx = n - 1;
        else {   // best effort: the vendor unfix value is -1 (not confirmed in this wrapper); the COMMIT below follows either way
            uint32_t r2[8] = {0};
            const uint32_t u[8] = {magic_saved, CMD_FIX_TARGET_OPPIDX, 1, 0, 0xffffffffu, 0, 0, 0};
            const int ru = send(u, r2, 2000);
            IOLog("K-gpu: thermal fallback: FIX(-1) unfix: %s (reply %d)\n", ru ? "no reply" : "sent", (int32_t)r2[4]);
            reply[4] = 0;
        }
    }
    reply[4] = 0;
    const uint32_t c[8] = {magic_saved, 8, 1, 0, (uint32_t)(n - 1), 0, 0, 0};
    const int r = send(c, reply, 2000);
    IOLog("K-gpu: thermal fallback: COMMIT of OPP %d: %s (reply %d)\n", n - 1, r ? "no reply" : "sent", (int32_t)reply[4]);
}

extern "C" void mt6897_gpu_mark(const char *what) {MK("%s\n", what);}   // v81b: Mali.cpp's markers

extern "C" bool mt6897_gpu_power_on(void) {   // Ken-u/Mali mali_start() (HakiOS patch 1): MFG1 on and kept on, no GPU reads here
    return run(2, 1);
}
