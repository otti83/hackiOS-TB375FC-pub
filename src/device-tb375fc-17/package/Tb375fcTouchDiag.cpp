// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS v23t: touch stage 0 + 1 diagnostics for the TB375FC (NT36532 TDDI on SPI2 of the MT6897). Read-only toward the
// touch IC: no firmware download, no reset GPIO (GPIO60), no engine/bootloader reset.
//
// Stage 0 (logged to the ring as "K-touch0:"):
//   - SPI2 controller registers (0x11012000, DT spi2@11012000, compatible "mediatek,mt6985-spi" = an IPM-design controller).
//   - The SPI2 bus clock gate: pericfg_ao 0x11036000 (DT syscon "mediatek,mt6897-pericfg_ao"), CLK_PERAOP_SPI2_BCLK = PERAO0
//     bit 14, status 0x10 (1 = gated), clear 0x28 (vendor drivers/clk/mediatek/clk-mt6897-peri.c, perao0_cg_regs,
//     GATE_PERAO0(CLK_PERAOP_SPI2_BCLK, 14), mtk_clk_gate_ops_setclr). If gated, this one documented CG-clear opens it.
//   - GPIO 9 (INT), 11..14 (SPI2 CLK/CS/MISO/MOSI), 60 (TP reset) mode/dir/din (pinctrl 0x10005000: DIR 0x000 + 0x10*bank,
//     DIN 0x200 + 0x10*bank, MODE 0x300 + 0x10*(pin/8), 4 bits per pin) and the pad input enables in iocfg_tm 0x11f20000
//     (GPIO9 IES 0x80 b19, GPIO11..14 IES 0x90 b12..15).
//   - EINT9: instance 3 ("eint-n", 0x11fe0000), index 5 (DT apirq mediatek,pins); status word 0x000, mask word 0x080.
// Stage 1 ("K-touch1:"): the NT36532 trim id at 0x1FB104 and the cascade flag at 0x1FB12C, read with the NvtProtocol read
//   sequence of UniXNU ShengNovatekTouch 3b44b1b7 (Apache-2.0; NvtProtocol.c nvt_set_page / read_at / nvt_identify), without
//   its engine reset (0x7FFF80 <- 0x5A) and bootloader reset (swrst 0x1FB43E <- 0x69): those are IC writes outside this stage.
//   Bytes sent to the IC (SPI mode 0, MSB first, CS held per transfer):
//     page select  FF  (addr>>15)&0xFF  (addr>>7)&0xFF            (NvtProtocol bus_write: byte0 | 0x80, i.e. FF stays FF)
//     read         (addr & 0x7F)  00  00 ...  (len + 2 bytes; data from rx byte 2; bit 7 clear = read)
//   Expected trim id bytes [3..5] = 32 65 03 (NT36532 family, [0] = 0x0E for the 'E' variant).
// Own code (DRIVER_PROVENANCE.md, authorized by the user's "full permission to the end"): the MT6897 IPM SPI transfer below, ported from our
//   loader's helio kernel/overlay/bsd/dev/mtk_tcm.c (spi_setup/spi_fifo, MT6768 classic controller) to the IPM register layout
//   whose facts come from Linux drivers/spi/spi-mt65xx.c (GPL-2.0: register offsets and bit meanings only, no code copied):
//   CMD bit19 IPM_NONIDLE_MODE, CMD bits 24:22 GET_TICKDLY, CFG1 bits 31:16 packet length - 1 (16 bits on IPM),
//   CFG1 15:8 packet loop - 1, CFG2 SCK high/low ticks - 1 at 0/16, CFG0 CS hold/setup ticks - 1 at 0/16 ("enhance timing"),
//   CFG3_IPM 0x40 bit3 HALF_DUPLEX_EN (cleared: full duplex). Module clock about 208 MHz (tb375fc-linux mt6897-lenovo-tb375fc.dts
//   loopback-timing note), so 104 ticks per half period is about 1 MHz (much slower if the module clock is lower).
// Boot argument: hakios-touch=1 (0 or absent: nothing runs).
// v23u: hakios-touch=2 adds stage 2 (a kernel thread polls GPIO9 every 5 ms, reads the 60-byte point data with the same read
//   sequence, decodes it and logs "K-touch2:" raw/decoded lines, rate-limited); hakios-touch=3 adds stage 3 (the decoded set is
//   published to ShengHidInput 71a40e76's native_touch_* and NativeHidInput is started by SiriusHidProbe.cpp). Still read-only
//   toward the IC: no firmware download, no reset GPIO, no engine/bootloader reset. Axis mapping: hakios-touch-swap (1),
//   hakios-touch-flipx (0), hakios-touch-flipy (0).
// v23v: raw report logging (the first 20 reports in full: point block 0x125800..+0x77 and the THP header peek +0x100..+0x11F;
//   then every changed point block, 20 lines/s, 2000 lines in all), FWINFO (+0x78) once, the first 10 SPI errors with the
//   controller state, one retry per report, a time-bounded finish wait, and hakios-touch-chunk (default 24 data bytes per transfer,
//   26 on the wire, below the 32-byte FIFO edge that every v23u read used).
// v23w: the report thread first host-downloads novatek_ts_fw_boe.bin into the IC's SRAM and boots it with UniXNU
//   ShengNovatekTouch's NvtProtocol.c (see "v23w" below); hakios-touch-fw=0 skips it, hakios-touch-hwreset=1 allows one GPIO60
//   pulse after a failed SPI path, hakios-touch-start=1 adds Sheng's post-download host commands.
// v23x: the v23w device run (four corners + upward swipes by hand) showed the display's vertical axis is the touch X axis
//   reversed (bottom edge = X 0, top = X 18399; left = Y 0), so hakios-touch-flipy now defaults to 1. Unattended checks:
//   htsyn=S publishes a synthetic upward swipe (raw X 20 -> 11000 at Y 14720, 26 frames, 10 ms apart, through
//   the same publish()/map path) at uptime S s and again at S + 120 s ("K-touch5:"); hfb (default 1, 0 = off) logs 96 x 60 thumbnails
//   of the GOP framebuffer (0xfc16f000, 2944 x 1840, stride 11776, 32 bpp; 4 bits per channel, "K-fb:") at S-10, S+3, S+15,
//   S+60, S+117, S+123, S+135, S+200 and S+300 s, read with aligned 32-bit loads only. The raw report dump cap is 400 lines.
#include <IOKit/IOLib.h>
#include <pexpert/pexpert.h>
#include <mach/vm_types.h>
#include <kern/clock.h>
extern "C" {
#include "NvtProtocol.h"   // UniXNU ShengNovatekTouch 3b44b1b (Apache-2.0), unmodified
}

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" kern_return_t kernel_thread_start(void (*)(void *, wait_result_t), void *, thread_t *);
extern "C" void thread_deallocate(thread_t);
extern "C" unsigned int ml_phys_read_word(vm_offset_t paddr);

extern "C" {volatile int32_t tb375fc_touch_stats[8];}   // [0] stage reached, [1] spi errors, [2] trim matched, [3] cascade

namespace {

constexpr uint32_t SPI2_PHYS = 0x11012000, PERAO_PHYS = 0x11036000, GPIO_PHYS = 0x10005000, IOCFG_TM_PHYS = 0x11f20000,
                   EINT_N_PHYS = 0x11fe0000;
constexpr uint32_t PERAO0_STA = 0x10, PERAO0_CLR = 0x28, SPI2_CG_BIT = 1u << 14;

// SPI (IPM design) register offsets and bits: Linux spi-mt65xx.c facts.
constexpr uint32_t SPI_CFG0 = 0x00, SPI_CFG1 = 0x04, SPI_TX_DATA = 0x10, SPI_RX_DATA = 0x14, SPI_CMD = 0x18, SPI_STATUS0 = 0x1c,
                   SPI_STATUS1 = 0x20, SPI_PAD_SEL = 0x24, SPI_CFG2 = 0x28, SPI_CFG3_IPM = 0x40;
constexpr uint32_t CMD_ACT = 1u << 0, CMD_RST = 1u << 2, CMD_CPHA = 1u << 8, CMD_CPOL = 1u << 9, CMD_TXMSBF = 1u << 12,
                   CMD_RXMSBF = 1u << 13, CMD_IPM_NONIDLE = 1u << 19;
constexpr uint32_t CMD_TICKDLY_SHIFT = 22, CMD_TICKDLY_MASK = 7u << 22;
constexpr uint32_t CFG3_HALF_DUPLEX_EN = 1u << 3, CFG3_HALF_DUPLEX_DIR = 1u << 2, CFG3_PIN_MODE_MASK = 3u;
constexpr uint32_t FIFO_BYTES = 32, SCK_TICKS = 104, CS_TICKS = 64, TICKDLY = 3;   // DT spi2 mediatek,tickdly = <3 0>

volatile uint32_t *spi, *perao, *gpio, *iocfg, *eint;

inline uint32_t rd(volatile uint32_t *b, uint32_t off) {return b[off / 4];}
inline void wr(volatile uint32_t *b, uint32_t off, uint32_t v) {b[off / 4] = v; __builtin_arm_dsb(0xf);}

}  // namespace

// The IPM packet math, exported for the host unit test (tests/mt6897_spi_ipm_test.py recomputes the same values).
extern "C" uint32_t tb375fc_spi_ipm_cfg1(uint32_t length, uint32_t cs_idle_ticks) {
    // One packet of `length` bytes, loop count 1: CFG1 = (length-1)<<16 | (loop-1)<<8 | (cs_idle-1).
    return ((length - 1) & 0xffffu) << 16 | (0u << 8) | ((cs_idle_ticks - 1) & 0xffu);
}
extern "C" uint32_t tb375fc_spi_ipm_cmd(unsigned mode, uint32_t tickdly) {
    uint32_t v = CMD_IPM_NONIDLE | CMD_TXMSBF | CMD_RXMSBF | ((tickdly << CMD_TICKDLY_SHIFT) & CMD_TICKDLY_MASK);
    if (mode & 1) v |= CMD_CPHA;
    if (mode & 2) v |= CMD_CPOL;
    return v;
}
extern "C" uint32_t tb375fc_spi_ipm_timing(uint32_t high_ticks, uint32_t low_ticks) {
    return ((high_ticks - 1) & 0xffffu) | ((low_ticks - 1) & 0xffffu) << 16;
}

namespace {

// v23v: [0] length [1] STATUS0 [2] STATUS0 before ACT [3] spins [4] CMD [5] CFG1 [6] CFG3 [7] STATUS1 (busy) [8] waited us
uint32_t spi_last_error[9], spi_last_spins, spi_max_ok_us;

// One full-duplex transfer of up to 32 bytes through the FIFO, polled. tx may be NULL (0x00 sent), rx may be NULL.
bool spi_fifo(const uint8_t *tx, uint8_t *rx, uint32_t length, uint32_t *status_out) {
    if (!length || length > FIFO_BYTES) return false;
    wr(spi, SPI_CMD, CMD_RST);
    wr(spi, SPI_CMD, 0);
    wr(spi, SPI_CFG2, tb375fc_spi_ipm_timing(SCK_TICKS, SCK_TICKS));
    wr(spi, SPI_CFG0, ((CS_TICKS - 1) & 0xffffu) | ((CS_TICKS - 1) & 0xffffu) << 16);
    wr(spi, SPI_PAD_SEL, 0);   // DT spi2 mediatek,pad-select = <0>
    wr(spi, SPI_CFG3_IPM, rd(spi, SPI_CFG3_IPM) & ~(CFG3_HALF_DUPLEX_EN | CFG3_HALF_DUPLEX_DIR | CFG3_PIN_MODE_MASK));
    wr(spi, SPI_CMD, tb375fc_spi_ipm_cmd(0, TICKDLY));
    wr(spi, SPI_CFG1, tb375fc_spi_ipm_cfg1(length, CS_TICKS));
    const uint32_t words = (length + 3) / 4;
    for (uint32_t w = 0; w < words; w++) {
        uint32_t v = 0;
        for (uint32_t b = 0; b < 4; b++) {
            const uint32_t at = w * 4 + b;
            v |= (uint32_t)(tx && at < length ? tx[at] : 0) << (8 * b);
        }
        wr(spi, SPI_TX_DATA, v);
    }
    const uint32_t stale = rd(spi, SPI_STATUS0);   // v23v: a finish bit left from before ACT (read-clear register)
    wr(spi, SPI_CMD, rd(spi, SPI_CMD) | CMD_ACT);
    // v23v: the wait is bounded by time (20 ms of uptime), not by IODelay(1) spins: v23u's 20000 spins were only "about 20 ms"
    // if IODelay(1) really takes 1 us. A spin cap stays as a guard in case the uptime clock does not advance.
    uint64_t t0 = 0, t = 0, limit = 0;
    clock_get_uptime(&t0);
    nanoseconds_to_absolutetime(20000000ull, &limit);
    uint32_t status = 0, spin = 0;
    // v45: htwait=<us> between status reads as a timer-free busy-wait (default 20); htwait=0 = the old IODelay(1).
    static int htwait = -1;
    static uint64_t htwaitTicks;
    if (htwait < 0) {
        unsigned v = 20; PE_parse_boot_argn("htwait", &v, sizeof v);
        htwait = v > 1000 ? 1000 : (int)v;
        nanoseconds_to_absolutetime((uint64_t)htwait * 1000ull, &htwaitTicks);
    }
    for (;; spin++) {
        status = rd(spi, SPI_STATUS0);
        if (status & 1) break;
        clock_get_uptime(&t);
        if ((t - t0 > limit && spin >= 1000) || spin >= 2000000) break;
        if (htwait == 0) {
            IODelay(1);
        } else {
            const uint64_t w0 = mach_absolute_time();
            while (mach_absolute_time() - w0 < htwaitTicks) __asm__ volatile("yield" ::: "memory");
        }
    }
    clock_get_uptime(&t);
    uint64_t elapsed_ns = 0;
    absolutetime_to_nanoseconds(t - t0, &elapsed_ns);
    if (status_out) *status_out = status;
    if (!(status & 1)) {
        // v23v: the context of the failure, for the first SPI errors of the report thread.
        spi_last_error[0] = length; spi_last_error[1] = status; spi_last_error[2] = stale; spi_last_error[3] = spin;
        spi_last_error[4] = rd(spi, SPI_CMD); spi_last_error[5] = rd(spi, SPI_CFG1); spi_last_error[6] = rd(spi, SPI_CFG3_IPM);
        spi_last_error[7] = rd(spi, SPI_STATUS1);
        spi_last_error[8] = (uint32_t)(elapsed_ns / 1000);
        return false;
    }
    spi_last_spins = spin;
    if (elapsed_ns / 1000 > spi_max_ok_us) spi_max_ok_us = (uint32_t)(elapsed_ns / 1000);
    for (uint32_t w = 0; w < words; w++) {
        const uint32_t v = rd(spi, SPI_RX_DATA);
        for (uint32_t b = 0; b < 4; b++) {
            const uint32_t at = w * 4 + b;
            if (rx && at < length) rx[at] = (uint8_t)(v >> (8 * b));
        }
    }
    return true;
}

void hex(char *out, const uint8_t *d, uint32_t n) {
    static const char digits[] = "0123456789abcdef";
    for (uint32_t i = 0; i < n; i++) {out[3 * i] = digits[d[i] >> 4]; out[3 * i + 1] = digits[d[i] & 15]; out[3 * i + 2] = ' ';}
    out[n ? 3 * n - 1 : 0] = 0;
}

// NvtProtocol nvt_set_page + read_at (ShengNovatekTouch 3b44b1b7), on the FIFO transfer. Returns 0 or a negative step.
int nvt_read(uint32_t addr, uint8_t *out, uint32_t len, bool quiet = false) {
    uint8_t page[3] = {0xff, (uint8_t)((addr >> 15) & 0xff), (uint8_t)((addr >> 7) & 0xff)};
    uint32_t st = 0;
    if (!spi_fifo(page, nullptr, sizeof page, &st)) {if (!quiet) IOLog("K-touch1: page select 0x%x failed (STATUS0 0x%x)\n", addr, st); return -1;}
    uint8_t tx[FIFO_BYTES] = {0}, rx[FIFO_BYTES] = {0};
    if (len + 2 > FIFO_BYTES) return -2;
    tx[0] = (uint8_t)(addr & 0x7f);
    if (!spi_fifo(tx, rx, len + 2, &st)) {if (!quiet) IOLog("K-touch1: read 0x%x failed (STATUS0 0x%x)\n", addr, st); return -3;}
    for (uint32_t i = 0; i < len; i++) out[i] = rx[i + 2];
    if (quiet) return 0;
    char line[3 * FIFO_BYTES + 1];
    hex(line, rx, len + 2);
    IOLog("K-touch1: read 0x%06x len %u raw rx: %s\n", addr, len, line);
    return 0;
}

void stage0(void) {
    IOLog("K-touch0: SPI2 0x%x CFG0 %08x CFG1 %08x CMD %08x STATUS0 %08x PAD_SEL %08x CFG2 %08x CFG3_IPM %08x\n", SPI2_PHYS,
          rd(spi, SPI_CFG0), rd(spi, SPI_CFG1), rd(spi, SPI_CMD), rd(spi, SPI_STATUS0), rd(spi, SPI_PAD_SEL), rd(spi, SPI_CFG2),
          rd(spi, SPI_CFG3_IPM));
    uint32_t cg = rd(perao, PERAO0_STA);
    IOLog("K-touch0: pericfg_ao PERAO0 STA 0x%08x: SPI2 bclk (bit14) %s\n", cg, (cg & SPI2_CG_BIT) ? "GATED" : "open");
    if (cg & SPI2_CG_BIT) {
        wr(perao, PERAO0_CLR, SPI2_CG_BIT);
        IOLog("K-touch0: SPI2 bclk opened by one CG-clear (0x%x <- 0x%x); STA now 0x%08x\n", PERAO_PHYS + PERAO0_CLR,
              SPI2_CG_BIT, rd(perao, PERAO0_STA));
    }
    static const unsigned pins[] = {9, 11, 12, 13, 14, 60};
    for (unsigned p : pins) {
        const unsigned bank = p / 32, bit = p % 32;
        const uint32_t mode = (rd(gpio, 0x300 + 0x10 * (p / 8)) >> (4 * (p % 8))) & 0xf;
        IOLog("K-touch0: GPIO%u mode %u dir %u din %u\n", p, mode, (rd(gpio, 0x000 + 0x10 * bank) >> bit) & 1,
              (rd(gpio, 0x200 + 0x10 * bank) >> bit) & 1);
    }
    IOLog("K-touch0: iocfg_tm IES80 %08x (GPIO9 b19) IES90 %08x (GPIO11..14 b12..15) DRV20 %08x PU c0 %08x\n",
          rd(iocfg, 0x80), rd(iocfg, 0x90), rd(iocfg, 0x20), rd(iocfg, 0xc0));
    IOLog("K-touch0: EINT-n STA0 %08x MASK0 %08x (EINT9 = instance 3 index 5)\n", rd(eint, 0x000), rd(eint, 0x080));
}

bool pins_ready(void) {
    // SPI2 needs GPIO11..14 in function 1 and the MISO pad (GPIO13) input-enabled; set them only if LK did not.
    bool changed = false;
    uint32_t m = rd(gpio, 0x310), want = (m & ~(0xffffu << 12)) | (0x1111u << 12);
    if (m != want) {wr(gpio, 0x310, want); changed = true;}
    uint32_t ies = rd(iocfg, 0x90);
    if ((ies & (0xfu << 12)) != (0xfu << 12)) {wr(iocfg, 0x90, ies | (0xfu << 12)); changed = true;}
    if (changed) IOLog("K-touch0: SPI2 pins set to function 1 / input enable (MODE310 %08x IES90 %08x)\n", rd(gpio, 0x310),
                       rd(iocfg, 0x90));
    return true;
}

}  // namespace

// ---- v23u: touch stage 2 (report decode) + stage 3 (ShengHidInput's native_touch_* producer) ----
// Report format (Novatek point data, super-resolution factor 10, as the Lenovo firmware sends it; facts from the vendor-derived
// tb375fc-linux drivers/input/touchscreen/nt36xxx.c:1990-2010, GPL, not copied): the event buffer 0x125800 holds, after the
// read's address/dummy bytes, 10 slots of 6 bytes: b0 = id << 3 | status (status 1 = down, 2 = move; id 1..10, 0 = empty),
// X = b1 << 8 | b2 (0..18399, the panel's short axis x10), Y = b3 << 8 | b4 (0..29439, long axis x10), b5 = width.
constexpr int TOUCH_X_MAX = 18400, TOUCH_Y_MAX = 29440;   // getevent -lp on Android: ABS_MT_POSITION_X 0..18400, Y 0..29440
constexpr int HID_X_UNITS = 30480, HID_Y_UNITS = 20320;   // ShengHidInput 71a40e76 NativeHidInput.cpp:291 normalisation (long, short)
extern "C" unsigned tb375fc_touch_decode(const uint8_t *buf, unsigned len, int *ids, int *xs, int *ys, unsigned max) {
    unsigned n = 0;
    for (unsigned slot = 0; slot < 10 && 6 * slot + 5 < len && n < max; slot++) {
        const uint8_t *p = buf + 6 * slot;
        const unsigned id = p[0] >> 3, status = p[0] & 7;
        if (!id || id > 10 || (status != 1 && status != 2)) continue;
        const int x = (p[1] << 8) | p[2], y = (p[3] << 8) | p[4];
        if (x >= TOUCH_X_MAX || y >= TOUCH_Y_MAX) continue;
        ids[n] = (int)id; xs[n] = x; ys[n] = y; n++;
    }
    return n;
}
// Panel coordinates (portrait touch axes) to ShengHidInput units for the landscape display (2944 x 1840): with swap the long touch
// axis (Y) becomes the display's X. hakios-touch-swap (default 1), hakios-touch-flipx / -flipy (default 0) adjust it.
extern "C" void tb375fc_touch_map(int tx, int ty, unsigned swap, unsigned flipx, unsigned flipy, int *hx, int *hy) {
    int dx, dy, dxmax, dymax;
    if (swap) {dx = ty; dy = tx; dxmax = TOUCH_Y_MAX; dymax = TOUCH_X_MAX;}
    else {dx = tx; dy = ty; dxmax = TOUCH_X_MAX; dymax = TOUCH_Y_MAX;}
    if (flipx) dx = dxmax - 1 - dx;
    if (flipy) dy = dymax - 1 - dy;
    *hx = (int)((long long)dx * HID_X_UNITS / dxmax);
    *hy = (int)((long long)dy * HID_Y_UNITS / dymax);
}

extern "C" {
// The board side of ShengHidInput (as UniXNU-sirius ac0c900 package/sirius_touch.c:134-145): the finger set behind a seqlock and
// the sink that wakes NativeHidInput's work loop.
volatile uint32_t native_touch_seq, native_touch_count, native_touch_hid_reports;
volatile int native_touch_xs[12], native_touch_ys[12], native_touch_ids[12];
static void (*touch_sink)(void *);
static void *touch_sink_context;
void native_touch_set_sink(void (*sink)(void *), void *context) {
    touch_sink_context = context;
    __asm__ volatile("dmb ish" ::: "memory");
    touch_sink = sink;
}
// [0] reports read, [1] spi errors, [2] contacts begun, [3] published frames, [4] last count, [5] irq-low polls, [6] firmware events
volatile uint32_t tb375fc_touch_live[8];
}

namespace {
unsigned map_swap = 1, map_flipx = 0, map_flipy = 1;

void publish(const int *ids, const int *xs, const int *ys, unsigned count) {
    // sirius_touch.c publish_contacts(): seq odd while writing, then the sink.
    native_touch_seq = native_touch_seq + 1;
    __asm__ volatile("dmb ish" ::: "memory");
    for (unsigned i = 0; i < count; i++) {
        int hx, hy;
        tb375fc_touch_map(xs[i], ys[i], map_swap, map_flipx, map_flipy, &hx, &hy);
        native_touch_ids[i] = ids[i]; native_touch_xs[i] = hx; native_touch_ys[i] = hy;
    }
    native_touch_count = count;
    __asm__ volatile("dmb ish" ::: "memory");
    native_touch_seq = native_touch_seq + 1;
    tb375fc_touch_live[3] = tb375fc_touch_live[3] + 1;
    void (*sink)(void *) = touch_sink;
    if (sink) sink(touch_sink_context);
}

// ---- v23v: raw report logging, SPI error context, THP/FWINFO probes ----
// The point block is chip bytes 0x00..0x77 of the event buffer (120 bytes: 10 slots of 6 bytes plus the pressure/extra bytes
// that Linux nt36xxx keeps at point_data[1 + 98 + i]); FWINFO starts right after it at +0x78 (ShengNovatekTouch NvtProtocol.h
// NVT_EVENT_FWINFO). The THP frame header peek is chip bytes +0x100..+0x11F (NvtProtocol.c nvt_peek_frame_header, read-only):
// if its integrity words are valid and its counter moves, the firmware runs in THP (host-processed matrix) mode, not in the
// coordinate mode that the decoder expects.
constexpr uint32_t EVENT_BUF = 0x125800, POINT_LEN = 120, FWINFO_OFF = 0x78, FWINFO_LEN = 38, THP_PEEK_OFF = 0x100,
                   THP_PEEK_LEN = 32;
unsigned chunk_len = 24;   // hakios-touch-chunk: bytes per read transfer (+2 address/dummy bytes on the wire), 1..30
uint32_t err_logged, err_recovered, err_failed, last_ok_us;

struct read_fail {int step; uint32_t addr, chunk;};

int read_block(uint32_t addr, uint8_t *out, uint32_t len, read_fail *f) {
    for (uint32_t done = 0; done < len;) {
        const uint32_t n = len - done < chunk_len ? len - done : chunk_len;
        const int rc = nvt_read(addr + done, out + done, n, true);
        if (rc) {f->step = rc; f->addr = addr + done; f->chunk = n; return rc;}
        done += n;
    }
    return 0;
}

uint64_t uptime_us(void) {
    uint64_t now = 0, ns = 0;
    clock_get_uptime(&now);
    absolutetime_to_nanoseconds(now, &ns);
    return ns / 1000;
}

// One read of the point block and the THP peek, retried once; the first 10 failures are logged with the controller state.
bool read_report(uint8_t *point, uint8_t *peek, bool irq) {
    for (unsigned attempt = 0; attempt < 2; attempt++) {
        read_fail f = {0, 0, 0};
        int rc = read_block(EVENT_BUF, point, POINT_LEN, &f);
        if (!rc) rc = read_block(EVENT_BUF + THP_PEEK_OFF, peek, THP_PEEK_LEN, &f);
        const uint64_t now = uptime_us();
        if (!rc) {
            if (attempt) err_recovered = err_recovered + 1;
            last_ok_us = (uint32_t)now;
            return true;
        }
        tb375fc_touch_live[1] = tb375fc_touch_live[1] + 1;
        if (err_logged < 10) {
            err_logged = err_logged + 1;
            const uint32_t *e = spi_last_error;
            IOLog("K-touch2: spi error %u (attempt %u) t=%llu ms %s 0x%06x chunk %u wire %u: STATUS0 %08x before-ACT %08x STATUS1 %08x "
                  "CMD %08x CFG1 %08x CFG3 %08x spins %u waited %u us; max ok %u us; %u us since last good read; GPIO9 %u irq %u\n",
                  err_logged, attempt, now / 1000, f.step == -1 ? "page-select" : f.step == -3 ? "read" : "other", f.addr, f.chunk,
                  e[0], e[1], e[2], e[7], e[4], e[5], e[6], e[3], e[8], spi_max_ok_us, (uint32_t)now - last_ok_us,
                  (rd(gpio, 0x200) >> 9) & 1, irq);
        }
        IODelay(500);
    }
    err_failed = err_failed + 1;
    return false;
}

void read_fwinfo(void) {
    uint8_t b[FWINFO_LEN] = {0};
    read_fail f = {0, 0, 0};
    if (read_block(EVENT_BUF + FWINFO_OFF, b, sizeof b, &f)) {IOLog("K-touch2: FWINFO read failed (step %d)\n", f.step); return;}
    char line[3 * FWINFO_LEN + 1];
    hex(line, b, sizeof b);
    IOLog("K-touch2: FWINFO +0x78: %s\n", line);
    // ShengNovatekTouch nvt_get_fw_info layout: b0 fw_ver, b1 = ~b0, b2 x_num, b3 y_num, b4..5 abs_x_max (BE), b6..7 abs_y_max,
    // b13 fw_type, b34..35 pid (LE).
    IOLog("K-touch2: FWINFO fw_ver 0x%02x check %s x_num %u y_num %u abs_x_max %u abs_y_max %u fw_type 0x%02x pid 0x%04x\n", b[0],
          (uint8_t)(b[0] + b[1]) == 0xff ? "ok" : "BAD", b[2], b[3], (b[4] << 8) | b[5], (b[6] << 8) | b[7], b[13],
          (b[35] << 8) | b[34]);
}

bool thp_valid(const uint8_t *h) {   // NvtProtocol.c nvt_peek_valid facts: CRC/marker words and their complements
    const uint16_t crc = (uint16_t)(h[4] | (h[5] << 8)), inv = (uint16_t)(h[12] | (h[13] << 8));
    const uint32_t mk = (uint32_t)h[8] | ((uint32_t)h[9] << 8) | ((uint32_t)h[10] << 16) | ((uint32_t)h[11] << 24);
    const uint32_t mi = (uint32_t)h[16] | ((uint32_t)h[17] << 8) | ((uint32_t)h[18] << 16) | ((uint32_t)h[19] << 24);
    return inv == (uint16_t)~crc && mi == ~mk;
}

// ---- v23w: firmware download and boot (UniXNU ShengNovatekTouch 3b44b1b NvtProtocol.c, unmodified, over our FIFO bus) ----
// v23v showed that the NT36532 firmware is not running on our boot path (FWINFO checksum bad, the event buffer and the THP
// header never change): LK does not load it; Android's nt36532.ko host-downloads /vendor/firmware/novatek_ts_fw_boe.bin
// at every boot. The NT36532 is flashless: the download goes to the IC's SRAM (ILM/DLM partitions, the bootloader CRC bank,
// BOOT_RDY), so it is gone at the next power cycle. NvtProtocol.c has no flash command (no erase/program/flash-page access).
// Sequence (NvtProtocol nvt_identify + nvt_download_firmware; every step logged as "K-touch4:"):
//   identify: engine reset 0x7FFF80 <- 0x5A, 11 ms; up to 5x { bootloader reset 0x1FB43E <- 0x69, 5 ms; trim id read }; ENB_CASC
//   download (up to 3 attempts): bootloader reset; BLD CRC bank (ILM/DLM destination, length, golden CRC at 0x1FB518..0x1FB530);
//     cascade image: TX_AUTO_COPY_EN 0x1FC925 <- 0x56; ILM/DLM/info/overlay partitions written to SRAM; wait for TX_AUTO_COPY_EN 0;
//     clear the reset-complete event (+0x60, 7 bytes); host cmd 0xAE (FW CRC enable) at +0x50; BOOT_RDY 0x1FB50D <- 1;
//     poll the reset state (+0x60) for 0xA0..0xAF, up to 60 x 10 ms.
// The tb375fc-linux port stopped at reset state 0x9F. Its own notes say its poll gave up after the vendor's 10 x 10 ms and then
// bootloader-reset the IC and downloaded again ("if the IC needs longer we keep killing it"), and it added its own DMA-CRC and
// auto-copy experiments. This path keeps Sheng's: no DMA-CRC writes, auto-copy 0x56, a 600 ms reset-state poll, no extra resets.
// GPIO60 (TP reset) is only pulsed with hakios-touch-hwreset=1, and only after the SPI path failed.
}  // namespace
extern "C" {
extern const uint32_t native_touch_firmware_size;   // generated at build time from a file outside Git (never committed)
extern const uint8_t native_touch_firmware[];
extern const char native_touch_firmware_sha256[];
volatile int32_t tb375fc_touch_dl[8];   // [0] result (1 ok, <0 failed stage), [1] attempt, [2] rc, [3] reset state, [4] ms
}
namespace {
uint32_t bus_page = 0xffffffffu;   // the page the IC has selected (from the last FF page-select transfer we sent)
unsigned bus_errors;

// v25: about 0.8 % of FIFO transfers never finish (STATUS0 stays 0 for 20 ms; the next transfer works). The download is ~8000
// transfers, so v24 run 1 failed all three whole-image attempts. Each transfer is now retried in place up to 3 times (writes are
// address-based, so resending a piece is idempotent; a data piece re-selects its page first).
uint32_t bus_retries, bus_retry_ok;
bool page_raw(uint32_t page) {
    const uint8_t sel[3] = {0xff, (uint8_t)((page >> 15) & 0xff), (uint8_t)((page >> 7) & 0xff)};
    return spi_fifo(sel, nullptr, sizeof sel, nullptr);
}
bool fifo_retry(const uint8_t *tx, uint8_t *rx, uint32_t len, bool reselect) {
    for (unsigned attempt = 0; attempt < 4; attempt++) {
        if (attempt) {
            bus_retries++;
            IODelay(200);
            if (reselect && !page_raw(bus_page)) continue;
        }
        if (spi_fifo(tx, rx, len, nullptr)) {if (attempt) bus_retry_ok++; return true;}
    }
    return false;
}
bool bus_page_select(uint32_t page) {
    const uint8_t sel[3] = {0xff, (uint8_t)((page >> 15) & 0xff), (uint8_t)((page >> 7) & 0xff)};
    if (!fifo_retry(sel, nullptr, sizeof sel, false)) return false;
    bus_page = page;
    return true;
}

// nvt_bus.xfer: NvtProtocol sends a page select (FF hi lo), a write (offset|0x80, data...) or a read (offset, dummy, 0...; data
// from rx byte 2) as one chip-select transfer of any length. The IPM FIFO path moves 32 bytes per transfer, so longer writes and
// reads are split at 31 / 30 data bytes and at every 128-byte page, each piece with its own page select and offset byte, and the
// page NvtProtocol selected is restored afterwards. (A 2-byte write at offset 0x7F would look like a page select; NvtProtocol
// issues none: its writes are 1, 3, 4, 6 and 7 bytes at fixed registers and the partition writes.)
int bus_xfer(void *, const uint8_t *tx, uint8_t *rx, size_t len) {
    if (!len) return -1;
    if (len == 3 && tx[0] == 0xff) {
        if (!bus_page_select(((uint32_t)tx[1] << 15) | ((uint32_t)tx[2] << 7))) {bus_errors++; return -1;}
        return 0;
    }
    if (len <= FIFO_BYTES) {
        if (!fifo_retry(tx, rx, (uint32_t)len, true)) {bus_errors++; return -1;}
        return 0;
    }
    const bool write = tx[0] & 0x80;
    const uint32_t base = bus_page, start = base | (tx[0] & 0x7f);
    const size_t total = write ? len - 1 : len - 2, max_piece = write ? FIFO_BYTES - 1 : FIFO_BYTES - 2;
    uint8_t t[FIFO_BYTES], r[FIFO_BYTES];
    for (size_t done = 0; done < total;) {
        const uint32_t a = start + (uint32_t)done, room = 0x80 - (a & 0x7f);
        size_t n = total - done;
        if (n > max_piece) n = max_piece;
        if (n > room) n = room;
        if ((a & ~0x7fu) != bus_page && !bus_page_select(a & ~0x7fu)) {bus_errors++; return -1;}
        for (unsigned i = 0; i < FIFO_BYTES; i++) t[i] = 0;
        if (write) {
            t[0] = (uint8_t)((a & 0x7f) | 0x80);
            for (size_t i = 0; i < n; i++) t[1 + i] = tx[1 + done + i];
            if (!fifo_retry(t, nullptr, (uint32_t)(n + 1), true)) {bus_errors++; return -1;}
        } else {
            t[0] = (uint8_t)(a & 0x7f);
            if (!fifo_retry(t, r, (uint32_t)(n + 2), true)) {bus_errors++; return -1;}
            if (rx) for (size_t i = 0; i < n; i++) rx[2 + done + i] = r[2 + i];
        }
        done += n;
    }
    if (bus_page != base && !bus_page_select(base)) {bus_errors++; return -1;}
    return 0;
}
void bus_delay(void *, unsigned ms) {IOSleep(ms);}

const struct nvt_bus nvt_bus_fifo = {nullptr, bus_xfer, bus_delay};
struct nvt_chip chip;
struct nvt_fw fw;

// FWINFO (+0x78) as nvt_get_fw_info checks it: b0 + b1 == 0xFF.
bool fwinfo_ok(bool log, const char *when) {
    uint8_t b[FWINFO_LEN] = {0};
    read_fail f = {0, 0, 0};
    if (read_block(EVENT_BUF + FWINFO_OFF, b, sizeof b, &f)) {IOLog("K-touch4: FWINFO read failed (%s)\n", when); return false;}
    const bool ok = (uint8_t)(b[0] + b[1]) == 0xff;
    if (log)
        IOLog("K-touch4: FWINFO %s: fw_ver 0x%02x check %s x_num %u y_num %u abs_x_max %u abs_y_max %u fw_type 0x%02x pid 0x%04x\n",
              when, b[0], ok ? "ok" : "BAD", b[2], b[3], (b[4] << 8) | b[5], (b[6] << 8) | b[7], b[13], (b[35] << 8) | b[34]);
    return ok;
}

void log_download_failure(int rc) {
    IOLog("K-touch4: download FAILED rc %d: attempt %u stage %u (1 reset 2 crc-bank 3 auto-copy-en 4 write 5 auto-copy-wait 6 crc-en "
          "7 boot-rdy 8 reset-state) stage-rc %d wait-value 0x%02x polls %u reset state %02x %02x %02x %02x %02x bus errors %u\n",
          rc, chip.dl_attempt, chip.dl_stage, chip.dl_rc, chip.dl_wait_value, chip.dl_polls, chip.dl_reset_state[0],
          chip.dl_reset_state[1], chip.dl_reset_state[2], chip.dl_reset_state[3], chip.dl_reset_state[4], bus_errors);
    if (chip.crc_valid)
        IOLog("K-touch4: BLD crc flags 0x%02x (bit2 done, bit0 ILM ok, bit1 DLM ok) ILM bin %08x golden %08x result %08x DLM bin %08x "
              "golden %08x result %08x\n", chip.crc_flags, chip.crc_bin[0], chip.crc_golden[0], chip.crc_result[0], chip.crc_bin[1],
              chip.crc_golden[1], chip.crc_result[1]);
    if (chip.sram_valid)
        IOLog("K-touch4: SRAM read-back: windows ILM-start %u ILM-end %u DLM-start %u; ILM bad %u (first %d) crc %08x, DLM bad %u "
              "(first %d) crc %08x\n", chip.sram_ok[0], chip.sram_ok[1], chip.sram_ok[2], chip.sram_bad[0], chip.sram_first_bad[0],
              chip.sram_crc[0], chip.sram_bad[1], chip.sram_first_bad[1], chip.sram_crc[1]);
}

// GPIO60 = TP reset (vendor DT novatek,reset-gpio). MT6897 GPIO: bank 1 bit 28; DIR 0x010 (+4 set, +8 clr), DOUT 0x110, MODE 0x370
// bits 16..19. Only with hakios-touch-hwreset=1 and only if the pin is in GPIO mode (0).
bool hw_reset_pulse(void) {
    const uint32_t bit = 1u << 28;
    const unsigned mode = (rd(gpio, 0x370) >> 16) & 0xf;
    IOLog("K-touch4: GPIO60 before: mode %u dir %u dout %u din %u\n", mode, (rd(gpio, 0x010) >> 28) & 1, (rd(gpio, 0x110) >> 28) & 1,
          (rd(gpio, 0x210) >> 28) & 1);
    if (mode != 0) {IOLog("K-touch4: GPIO60 not in GPIO mode: no hardware reset\n"); return false;}
    wr(gpio, 0x110 + 8, bit);   // DOUT low
    wr(gpio, 0x010 + 4, bit);   // output
    IOSleep(5);
    wr(gpio, 0x110 + 4, bit);   // DOUT high: release
    IOSleep(20);
    IOLog("K-touch4: GPIO60 after: dir %u dout %u din %u (pulsed low 5 ms, released, 20 ms)\n", (rd(gpio, 0x010) >> 28) & 1,
          (rd(gpio, 0x110) >> 28) & 1, (rd(gpio, 0x210) >> 28) & 1);
    return true;
}

int identify_and_download(void) {
    static uint8_t *scratch, *rxbuf;
    if (!scratch) scratch = (uint8_t *)IOMalloc(NVT_TRANSFER_LEN + 8);
    if (!rxbuf) rxbuf = (uint8_t *)IOMalloc(NVT_READ_MAX + 2);
    if (!scratch || !rxbuf) return -12;
    chip = {};
    chip.bus = &nvt_bus_fifo;
    chip.scratch = scratch;
    chip.rxbuf = rxbuf;
    chip.reset_retries = 60;   // as Sheng: 600 ms, not the vendor's 100 ms
    int rc = nvt_identify(&chip);
    IOLog("K-touch4: identify rc %d: id %02x %02x %02x %02x %02x %02x cascade %d map %s bus errors %u\n", rc, chip.id[0], chip.id[1],
          chip.id[2], chip.id[3], chip.id[4], chip.id[5], chip.cascade, chip.map ? chip.map->name : "-", bus_errors);
    if (rc) return rc;
    const uint64_t t0 = uptime_us();
    rc = nvt_download_firmware(&chip, &fw);
    const uint32_t ms = (uint32_t)((uptime_us() - t0) / 1000);
    tb375fc_touch_dl[1] = (int32_t)chip.dl_attempt; tb375fc_touch_dl[2] = rc; tb375fc_touch_dl[3] = chip.dl_reset_state[0];
    tb375fc_touch_dl[4] = (int32_t)ms;
    if (rc) {log_download_failure(rc); return rc;}
    IOLog("K-touch4: download OK in %u ms (attempt %u): reset state %02x %02x %02x %02x %02x after %u polls; bus errors %u\n", ms,
          chip.dl_attempt, chip.dl_reset_state[0], chip.dl_reset_state[1], chip.dl_reset_state[2], chip.dl_reset_state[3],
          chip.dl_reset_state[4], chip.dl_polls, bus_errors);
    return 0;
}

// Returns true when the firmware runs (already, or after the download).
bool firmware_bring_up(void) {
    if (fwinfo_ok(true, "before")) {IOLog("K-touch4: firmware already running: no download\n"); tb375fc_touch_dl[0] = 2; return true;}
    unsigned allow = 1, hw = 0, start = 0;
    PE_parse_boot_argn("hakios-touch-fw", &allow, sizeof allow);
    PE_parse_boot_argn("hakios-touch-hwreset", &hw, sizeof hw);
    PE_parse_boot_argn("hakios-touch-start", &start, sizeof start);
    if (!allow) {IOLog("K-touch4: hakios-touch-fw=0: no download\n"); return false;}
    IOLog("K-touch4: firmware image %u bytes sha256 %s\n", native_touch_firmware_size, native_touch_firmware_sha256);
    if (!native_touch_firmware_size) {IOLog("K-touch4: no firmware in this build: no download\n"); tb375fc_touch_dl[0] = -1; return false;}
    int rc = nvt_fw_parse(&fw, native_touch_firmware, native_touch_firmware_size);
    IOLog("K-touch4: parse rc %d: %u partitions, cascade_2nd_header %d; ILM bin 0x%x sram 0x%x size 0x%x crc %08x; DLM bin 0x%x sram 0x%x "
          "size 0x%x crc %08x\n", rc, fw.count, fw.cascade_2nd_header, fw.part[0].bin_addr, fw.part[0].sram_addr, fw.part[0].size,
          fw.part[0].crc, fw.part[1].bin_addr, fw.part[1].sram_addr, fw.part[1].size, fw.part[1].crc);
    if (rc) {tb375fc_touch_dl[0] = -2; return false;}
    for (unsigned i = 2; i < fw.count; i++)
        IOLog("K-touch4: partition %u %s bin 0x%x sram 0x%x size 0x%x\n", i, fw.part[i].name, fw.part[i].bin_addr, fw.part[i].sram_addr,
              fw.part[i].size);
    rc = identify_and_download();
    if (rc && hw) {
        IOLog("K-touch4: SPI software reset path failed (rc %d): hakios-touch-hwreset=1, pulsing GPIO60 and trying once more\n", rc);
        if (hw_reset_pulse()) rc = identify_and_download();
    }
    if (rc) {tb375fc_touch_dl[0] = -3; return false;}
    tb375fc_touch_dl[0] = 1;
    IOSleep(50);
    const bool ok = fwinfo_ok(true, "after download");
    if (start) {   // optional: Sheng's post-download host commands (idle baseline update 0x19, doze delay, doze mode 0x01/0x02)
        struct nvt_fw_info info;
        rc = nvt_start_scanning(&chip, &info);
        IOLog("K-touch4: hakios-touch-start=1: nvt_start_scanning rc %d fw_ver 0x%02x x_num %u y_num %u abs %u/%u pid 0x%04x\n", rc,
              info.fw_ver, info.x_num, info.y_num, info.abs_x_max, info.abs_y_max, info.pid);
    }
    return ok;
}

// v89q: boot-arg hlq=1 = quiet run (see Mali.cpp)
static bool hlq() {static int v = -1; if (v < 0) {unsigned a = 0; PE_parse_boot_argn("hlq", &a, sizeof a); v = a == 1;} return v;}
constexpr unsigned DUMP_FIRST = 20, DUMP_LINES_PER_S = 20;
unsigned dump_total_lines = 40;   // v36b: htdump=N caps the raw report dump lines (default 400 as before); the pmsg ring is 512 KiB
unsigned dump_lines, dump_dropped;
uint64_t bucket_us;   // token bucket: the time at which the bucket was empty; tokens = (now - bucket_us) * 20/s, capped at 20

bool take_lines(unsigned lines, bool force) {
    if (hlq()) return false;
    if (dump_lines + lines > dump_total_lines) {dump_dropped = dump_dropped + 1; return false;}
    if (force) {dump_lines += lines; return true;}   // the first 20 reports: not charged to the rate limit
    const uint64_t now = uptime_us(), full = 1000000ull;   // 20 tokens = 1 s of refill
    if (now - bucket_us > full) bucket_us = now - full;
    const uint64_t cost = (uint64_t)lines * (1000000ull / DUMP_LINES_PER_S);
    if (now - bucket_us < cost) {dump_dropped = dump_dropped + 1; return false;}
    bucket_us += cost;
    dump_lines += lines;
    return true;
}

void dump_report(unsigned n, const uint8_t *point, const uint8_t *peek, bool irq, bool with_peek) {
    char line[3 * 60 + 1];
    const uint64_t ms = uptime_us() / 1000;
    hex(line, point, 60);
    IOLog("K-touch2: rep %u t=%llu irq %u thp c%u t%u %s | 00: %s\n", n, ms, irq, peek[2] | (peek[3] << 8), peek[24],
          thp_valid(peek) ? "valid" : "invalid", line);
    hex(line, point + 60, 60);
    IOLog("K-touch2: rep %u 60: %s\n", n, line);
    if (with_peek) {
        hex(line, peek, THP_PEEK_LEN);
        IOLog("K-touch2: rep %u thp+0x100: %s\n", n, line);
    }
}

// ---- v23x: synthetic swipe and framebuffer thumbnails ----
unsigned page_n = 0;   // v59: htpg=N synthetic page swipes
unsigned synth_s = 240, fbshot = 1;   // v24: the synthetic swipe is on by default at hakios-touch>=2 (htsyn=0 turns it off)

extern "C" void hakios_disp_trace_arm(void);   // v39 review fix: K-dtr, the unlock-window time series (LegacyDisplayProbe.cpp)
void synth_swipe(unsigned k) {
    if (k == 0) hakios_disp_trace_arm();   // v39 review fix (reviewer item 2)
    int ids[1] = {1}, xs[1] = {0}, ys[1] = {14720};
    int hx0 = 0, hy0 = 0, hx1 = 0, hy1 = 0;
    tb375fc_touch_map(20, 14720, map_swap, map_flipx, map_flipy, &hx0, &hy0);
    tb375fc_touch_map(11000, 14720, map_swap, map_flipx, map_flipy, &hx1, &hy1);
    IOLog("K-touch5: synthetic swipe %u at t=%llu ms: raw X 20 -> 11000 Y 14720 = hid %d,%d -> %d,%d (26 frames, 10 ms)\n", k,
          uptime_us() / 1000, hx0, hy0, hx1, hy1);
    for (int i = 0; i <= 25; i++) {
        xs[0] = 20 + i * (11000 - 20) / 25;
        publish(ids, xs, ys, 1);
        IOSleep(10);
    }
    publish(ids, xs, ys, 0);
    IOLog("K-touch5: synthetic swipe %u done (hid reports %u)\n", k, native_touch_hid_reports);
}

// v59: a synthetic horizontal swipe that pages the home screen: raw X is the display's vertical axis (9200 = the middle), raw Y the horizontal axis (left = 0).
volatile uint64_t hk_page_start_us = 0, hk_page_lift_us = 0;   // v91: the hitch timeline's swipe start and finger lift (uptime us)
volatile unsigned hk_page_k = 0;
void synth_page(unsigned k) {
    hk_page_k = k;
    hk_page_lift_us = 0;
    hk_page_start_us = uptime_us();
    const int y0 = (k & 1) ? 8000 : 22000, y1 = (k & 1) ? 22000 : 8000;   // even: the finger goes right -> left (the next page), odd: back
    int ids[1] = {1}, xs[1] = {9200}, ys[1] = {y0};
    IOLog("K-touch5: synthetic page swipe %u at t=%llu ms: raw Y %d -> %d at X 9200 (26 frames, 10 ms; hid reports %u)\n", k, uptime_us() / 1000, y0, y1,
          native_touch_hid_reports);
    for (int i = 0; i <= 25; i++) {
        ys[0] = y0 + i * (y1 - y0) / 25;
        publish(ids, xs, ys, 1);
        IOSleep(10);
    }
    hk_page_lift_us = uptime_us();   // v91
    publish(ids, xs, ys, 0);
}

// v59 (freeze diagnostics, log only): every 5 s a K-z5 line; one dump of backboardd / SpringBoard / hid* when backboardd made no GPU submit for 5 s while HID
// reports kept arriving.
extern "C" volatile uint64_t hakios_mali_last_bbd_us;
extern "C" size_t hakios_mali_procs(char *out, size_t size);
extern "C" size_t hakios_mali_host_summary(char *out, size_t size);   // v60
extern "C" size_t hakios_mali_cost_summary(char *out, size_t size);   // v64
extern "C" void hakios_freeze_dump(const char *why);
extern "C" void hakios_widget_dump(const char *why);   // v63
// v89: the time one console line takes (IOLog of 196 characters, 8 times, CNTVCT ticks): at 20 s (before the display is handed over) and at 100 s (iOS running)
void logCost(unsigned sec) {
    char pad[197];
    for (unsigned i = 0; i < 196; i++) pad[i] = (char)('a' + i % 26);
    pad[196] = 0;
    uint64_t freq = 0, mn = ~0ULL, mx = 0, sum = 0;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    if (!freq) freq = 1000000;
    for (unsigned i = 0; i < 8; i++) {
        uint64_t a, b;
        __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(a));
        IOLog("K-logcost: %s\n", pad);
        __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(b));
        const uint64_t d = (b - a) * 1000000 / freq;
        if (d < mn) mn = d;
        if (d > mx) mx = d;
        sum += d;
    }
    IOLog("K-logcost: t=%u s: 8 lines of 196 B: %llu us min, %llu us mean, %llu us max per IOLog\n", sec, (unsigned long long)mn, (unsigned long long)(sum / 8), (unsigned long long)mx);
}

// v92: the staged system apps' union over /Applications (stage 5 = mounted and both probes visible) and the LaunchServices drop (removed*1000+looked)
extern "C" volatile int hakios_staged_union_stage, hakios_staged_union_status, hakios_ls_drop_status, hakios_ls_drop_errors;
extern "C" volatile int hakios_ulog_reset_status, hakios_ulog_union_down, hakios_ulog_truncations, native_gpu_addon2_stage, native_gpu_addon2_status;   // v93h
extern "C" volatile int hakios_usrbin_union_stage, hakios_usrbin_union_status;   // v96
extern "C" volatile int hakios_usrsbin_build_stage, hakios_usrsbin_build_status, hakios_usrsbin_union_stage, hakios_usrsbin_union_status;   // v114
// v93 (log only): the os_log mirror of chronod and pkd (their launchd jobs from the GPU addon set OS_ACTIVITY_DT_MODE and send stderr
// to /private/var/tmp): keyword lines to the console at hulog s (default 250; 0 = off)
extern "C" int hakios_dump_file_lines(const char *tag, const char *path, const char *const *keys, unsigned nkeys, unsigned max_lines);
static void ulogDump() {
    static const char *const keys[] = {"error", "fail", "denied", "invalid", "reject", "not found", "unable", "refus", "timeout", "crash",
                                       "extension", "widget", "plugin", "sandbox", "entitle", "container", "launch"};
    hakios_dump_file_lines("chronod", "/private/var/hk-ulog/chronod.log", keys, sizeof keys / sizeof keys[0], 150);
    hakios_dump_file_lines("pkd", "/private/var/hk-ulog/pkd.log", keys, sizeof keys / sizeof keys[0], 120);
}
// v95 (log only): hk-oslogd's unified-log rows (/private/var/hk-ulog/oslog.log, "ox<g>|..."), one group of at most 210 rows per second
static void oslogDump(unsigned group) {
    char key[8];
    snprintf(key, sizeof key, "ox%u|", group);
    const char *const keys[] = {key};
    hakios_dump_file_lines("oslog", "/private/var/hk-ulog/oslog.log", keys, 1, 210);
}
void freezeThread(void *, wait_result_t) {
    uint32_t hist[8] = {};
    unsigned dumps = 0, widgetAt = 0, widgetDone = 0;   // v63: boot-arg hwdump=T: the widget path's threads at uptime T s and T+40 s
    PE_parse_boot_argn("hwdump", &widgetAt, sizeof widgetAt);
    unsigned z5 = 30;   // v76: one K-z5 triple every 30 s (v75b 15 s, was 5 s): the 512 KiB ring wrapped in v75/v75c; boot-arg hz5=<s>
    PE_parse_boot_argn("hz5", &z5, sizeof z5);
    if (z5 < 1) z5 = 1;
    uint64_t lastDump = 0;
    for (unsigned sec = 0;; sec++) {
        IOSleep(1000);
        const uint64_t last = hakios_mali_last_bbd_us;   // read before "now": a later submit can then never make now < last
        const uint64_t now = uptime_us();
        const uint32_t hid = native_touch_hid_reports;
        hist[sec & 7] = hid;
        if (widgetAt && widgetDone < 2 && now / 1000000 >= widgetAt + 40ull * widgetDone) {
            char why[64];
            snprintf(why, sizeof why, "widgets: chronod / WidgetRenderer / SpringBoard at %llu s", (unsigned long long)(now / 1000000));
            ++widgetDone;
            hakios_widget_dump(why);
        }
        const uint32_t delta = sec >= 5 ? hid - hist[(sec + 3) & 7] : 0;   // the reports of the last 5 s
        if (sec == 20 || sec == 100) logCost(sec);   // v89: what one console line costs
        {static unsigned hulog = ~0u; if (hulog == ~0u) {hulog = 250; PE_parse_boot_argn("hulog", &hulog, sizeof hulog);} if (hulog && sec == hulog) ulogDump(); if (hulog && sec > hulog && sec <= hulog + 5) oslogDump(sec - hulog - 1);}   // v93 (v93c: the 16 MiB cap runs in its own kernel thread)
        if (sec == 32) IOLog("K-ulog: usrbin union stage %d status %d\n", hakios_usrbin_union_stage, hakios_usrbin_union_status);   // v96
        if (sec == 33) IOLog("K-ulog: usrsbin bluetoothd build stage %d status %d; union stage %d status %d\n", hakios_usrsbin_build_stage, hakios_usrsbin_build_status, hakios_usrsbin_union_stage, hakios_usrsbin_union_status);   // v114
        if (sec == 31) IOLog("K-ulog: reset %d union-down %d truncations %d; LaunchDaemons union stage %d status %d\n", hakios_ulog_reset_status, hakios_ulog_union_down, hakios_ulog_truncations, native_gpu_addon2_stage, native_gpu_addon2_status);   // v93h
        if (sec == 30) IOLog("K-apps: staged union stage %d status %d; LaunchServices drop %d errors %d\n", hakios_staged_union_stage, hakios_staged_union_status, hakios_ls_drop_status, hakios_ls_drop_errors);   // v92
        if (sec % z5 == z5 - 1 && !hlq()) {
            char procs[320];
            hakios_mali_procs(procs, sizeof procs);
            char host[480];
            hakios_mali_host_summary(host, sizeof host);
            IOLog("K-z5: t=%llu s hid %u (+%u in 5 s) backboardd last GPU submit %llu ms ago; Mali calls (pid name calls/submits): %s\n", now / 1000000, hid, delta,
                  last && now >= last ? (now - last) / 1000 : 0ULL, procs);
            IOLog("K-z5: %s\n", host);
            hakios_mali_cost_summary(host, sizeof host);
            IOLog("K-z5: %s\n", host);
        }
        const uint32_t recent = sec >= 2 ? hid - hist[(sec + 6) & 7] : 0;   // v61: touch still arriving in the last 2 s (a quiet screen after one swipe is not a freeze)
        if (last && now >= last && delta && recent && now - last >= 5000000ULL && dumps < 2 && (!dumps || now - lastDump >= 30000000ULL)) {
            char why[80];
            snprintf(why, sizeof why, "backboardd: no GPU submit for %llu ms, HID +%u in 5 s", (now - last) / 1000, delta);
            ++dumps;
            lastDump = now;
            hakios_freeze_dump(why);
        }
    }
}

// v89: stall diagnostic (log only): in the paging window htsyn+10 .. htsyn+25 s, while frames were flowing (the previous interval under 30 ms) and touch
// reports arrived in the last 2 s, a gap of 45 ms without a completed frame dumps backboardd / SpringBoard / hid* once (hakios_freeze_dump): at most 3 per
// touch burst and 6 in all, so the threads' states are those of the stall itself, not of the frame after it.
extern "C" volatile uint64_t native_gop_flip_stats[12];
void stallThread(void *, wait_result_t) {
    unsigned synth = 240;
    PE_parse_boot_argn("htsyn", &synth, sizeof synth);
    unsigned hht = 0;
    PE_parse_boot_argn("hht", &hht, sizeof hht);   // v91: the hitch timeline replaces the stall dumps
    if (!synth || hlq() || hht) return;
    unsigned dumps = 0, burst = 0;
    uint64_t lastCount = 0, lastChange = 0, prevInterval = 0, lastHidChange = 0;
    uint32_t lastHid = native_touch_hid_reports;
    bool armed = false;
    for (;;) {
        const uint64_t now = uptime_us(), sec = now / 1000000;
        if (sec >= synth + 25) return;   // the window is over
        if (sec + 1 < synth + 10) {IOSleep(500); lastHid = native_touch_hid_reports; continue;}   // far before it: coarse polling
        IOSleep(5);
        if (sec < synth + 10) continue;
        const uint32_t hid = native_touch_hid_reports;
        if (hid != lastHid) {lastHid = hid; lastHidChange = now;}
        if (lastHidChange && now - lastHidChange > 2000000ULL) burst = 0;
        const uint64_t c = native_gop_flip_stats[0];
        if (c != lastCount) {prevInterval = lastChange ? now - lastChange : 0; lastChange = now; lastCount = c; armed = true; continue;}
        if (armed && prevInterval && prevInterval < 30000 && now - lastChange >= 45000 && dumps < 6 && burst < 3 && lastHidChange && now - lastHidChange < 2000000ULL) {
            armed = false;
            ++dumps; ++burst;
            char why[96];
            snprintf(why, sizeof why, "stall: no frame for %llu ms (the one before came %llu ms after its predecessor)", (unsigned long long)((now - lastChange) / 1000),
                     (unsigned long long)(prevInterval / 1000));
            hakios_freeze_dump(why);
        }
    }
}

// v91 (log only, reviewer experiment 1): the hitch timeline. Boot-arg hht=N traces N page swipes (from the third one on): from the swipe's start
// for 600 ms, a 1 ms sampler records SpringBoard's main thread state (P/E on a core, r runnable, w/u waiting + block hint) and what every core
// runs (S SB main, s other SB, B backboardd, k kernel, o other, . idle), plus the frame offers (O), backboardd GPU submits (G) and HID reports
// (H) in 2 ms buckets on one clock. After the window: 2 x 150-char lines per row, the main thread's on-core / runnable totals, the lift offset
// and the other tasks seen on cores. Nothing is changed.
struct hk_hitch_s {
    char sb, hint, cpu[8];
    uint64_t sb_cpu_mach, sb_runnable_mach;
    void *other[8];
    uint64_t sb_tid;
    uint64_t kpc[8], slide;   // v91w
};
extern "C" int hakios_hitch_attach(void);
extern "C" void hakios_hitch_sample(hk_hitch_s *s);
extern "C" void hakios_hitch_name(void *want, char *buf, size_t size);
static int hkRank(char c, const char *order) {for (int i = 0; order[i]; i++) if (order[i] == c) return 20 - i; return 0;}
void hitchThread(void *, wait_result_t) {
    unsigned hht = 0;
    PE_parse_boot_argn("hht", &hht, sizeof hht);
    if (!hht || !page_n) return;
    constexpr unsigned NB = 490, BUS = 2000, ROWS = 11;   // v91w: 980 ms in 2 ms buckets (was 600 ms); rows: SB, HN, C0..C7, EV
    static char row[ROWS][NB + 1];
    static void *oTask[24];
    static unsigned oCount[24];
    static uint64_t kPc[2][24];   // v91w: kernel pcs seen on 'k' (0) and 'B' (1) cores, newest irq pc under 2 ms old
    static unsigned kCnt[2][24];
    static const char *const rowName[ROWS] = {"SB", "HN", "C0", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "EV"};
    uint64_t seen = 0;
    unsigned traced = 0;
    for (;;) {
        IOSleep(3);
        const uint64_t st = hk_page_start_us;
        if (!st || st == seen) continue;
        seen = st;
        const unsigned k = hk_page_k;
        if (k < 2) continue;
        if (traced >= hht) return;
        ++traced;
        const int att = hakios_hitch_attach();
        for (unsigned r = 0; r < ROWS; r++) {for (unsigned b = 0; b < NB; b++) row[r][b] = ' '; row[r][NB] = 0;}
        for (unsigned i = 0; i < 24; i++) {oTask[i] = nullptr; oCount[i] = 0;}
        unsigned oDropped = 0, samples = 0, kDropped = 0;
        for (unsigned w = 0; w < 2; w++) for (unsigned i = 0; i < 24; i++) {kPc[w][i] = 0; kCnt[w][i] = 0;}
        uint64_t lastOffer = native_gop_flip_stats[0], lastSub = hakios_mali_last_bbd_us;
        uint32_t lastHid = native_touch_hid_reports;
        hk_hitch_s s;
        hakios_hitch_sample(&s);
        const uint64_t cpu0 = s.sb_cpu_mach, run0 = s.sb_runnable_mach, t0 = uptime_us();
        uint64_t cpuL = 0, runL = 0, tL = 0, cpu1 = cpu0, run1 = run0, t1 = t0;
        for (;;) {
            const uint64_t now = uptime_us();
            if (now < st) {IOSleep(1); continue;}
            const uint64_t off = now - st;
            if (off >= (uint64_t)NB * BUS) break;
            const unsigned b = (unsigned)(off / BUS);
            hakios_hitch_sample(&s);
            ++samples;
            const uint64_t lift = hk_page_lift_us;
            if (lift && !tL && now >= lift) {cpuL = s.sb_cpu_mach; runL = s.sb_runnable_mach; tL = now;}
            cpu1 = s.sb_cpu_mach; run1 = s.sb_runnable_mach; t1 = now;
            if (hkRank(s.sb, "PErux?w") > hkRank(row[0][b], "PErux?w")) row[0][b] = s.sb;
            if (s.hint != '.') row[1][b] = s.hint; else if (row[1][b] == ' ') row[1][b] = '.';
            for (unsigned i = 0; i < 8; i++) {
                if (hkRank(s.cpu[i], "SBsok.-") > hkRank(row[2 + i][b], "SBsok.-")) row[2 + i][b] = s.cpu[i];
                if ((s.cpu[i] == 'k' || s.cpu[i] == 'B') && s.kpc[i] >= 0xfffffe0000000000ULL) {
                    const unsigned w = s.cpu[i] == 'k' ? 0 : 1;
                    unsigned j = 0;
                    while (j < 24 && kPc[w][j] && kPc[w][j] != s.kpc[i]) j++;
                    if (j < 24) {kPc[w][j] = s.kpc[i]; kCnt[w][j]++;} else kDropped++;
                }
                if (s.cpu[i] == 'o' && s.other[i]) {
                    unsigned j = 0;
                    while (j < 24 && oTask[j] && oTask[j] != s.other[i]) j++;
                    if (j < 24) {oTask[j] = s.other[i]; oCount[j]++;} else oDropped++;
                }
            }
            const uint64_t c = native_gop_flip_stats[0], g = hakios_mali_last_bbd_us;
            const uint32_t h = native_touch_hid_reports;
            unsigned ev = (row[10][b] >= '0' && row[10][b] <= '7') ? (unsigned)(row[10][b] - '0') : 0;
            if (c != lastOffer) {ev |= 1; lastOffer = c;}
            if (g != lastSub) {ev |= 2; lastSub = g;}
            if (h != lastHid) {ev |= 4; lastHid = h;}
            row[10][b] = ev ? (char)('0' + ev) : '.';
            IOSleep(1);
        }
        const uint64_t lift = hk_page_lift_us;
        uint64_t ns1 = 0, ns2 = 0, ns3 = 0, ns4 = 0;
        absolutetime_to_nanoseconds(cpu1 - cpu0, &ns1);
        absolutetime_to_nanoseconds(run1 - run0, &ns2);
        if (tL) {absolutetime_to_nanoseconds(cpu1 - cpuL, &ns3); absolutetime_to_nanoseconds(run1 - runL, &ns4);}
        IOLog("K-ht: swipe %u start t=%llu ms lift +%llu ms samples %u attach %d sb tid %llu | window %llu ms: SB main on-core %llu us runnable+running %llu us"
              " | after lift %llu ms: on-core %llu us runnable+running %llu us\n", k, (unsigned long long)(st / 1000),
              (unsigned long long)(lift > st ? (lift - st) / 1000 : 0), samples, att, (unsigned long long)s.sb_tid, (unsigned long long)((t1 - t0) / 1000),
              (unsigned long long)(ns1 / 1000), (unsigned long long)(ns2 / 1000), (unsigned long long)(tL ? (t1 - tL) / 1000 : 0),
              (unsigned long long)(ns3 / 1000), (unsigned long long)(ns4 / 1000));
        for (unsigned r = 0; r < ROWS; r++) {
            char half[NB / 2 + 1];
            for (unsigned hh = 0; hh < 2; hh++) {
                memcpy(half, row[r] + hh * (NB / 2), NB / 2);
                half[NB / 2] = 0;
                IOLog("K-ht: %u %s %u|%s|\n", k, rowName[r], hh * (NB / 2) * 2, half);
            }
        }
        char line[400];
        size_t len = 0;
        line[0] = 0;
        for (unsigned j = 0; j < 24 && oTask[j] && len < sizeof line - 48; j++) {
            char nm[32];
            hakios_hitch_name(oTask[j], nm, sizeof nm);
            len += (size_t)snprintf(line + len, sizeof line - len, " %s:%u", nm, oCount[j]);
        }
        IOLog("K-ht: %u others (name:samples)%s dropped %u\n", k, line, oDropped);
        for (unsigned w = 0; w < 2; w++) {
            len = 0; line[0] = 0;
            for (unsigned j = 0; j < 24 && kPc[w][j] && len < sizeof line - 24; j++)
                len += (size_t)snprintf(line + len, sizeof line - len, " %llx:%u", (unsigned long long)(kPc[w][j] - s.slide), kCnt[w][j]);
            IOLog("K-ht: %u kpc %s (unslid pc:samples)%s dropped %u\n", k, w ? "B" : "k", line, kDropped);
        }
    }
}

constexpr uint32_t FB_PHYS = 0xfc16f000, FB_W = 2944, FB_H = 1840, FB_STRIDE = 11776, SHOT_W = 96, SHOT_H = 60;

// v33 (own diagnostic): one line of the display path's counters with every thumbnail, so an unattended run tells whether the frames on the panel
// come from swaps the display took (and from which kind of surface they were refused) and how often a copy ran while the render server's GPU
// queues still had work. Counters of LegacyDisplayProbe.cpp (UniXNU-sirius, kept in memory only until now) and its v33 hakios_copy_gpu.
extern "C" {
extern volatile uint32_t native_legacy_swap_accepted_count, native_legacy_swap_rejected_count, native_legacy_rej_reason;
extern volatile uint64_t native_legacy_rej_surface[7];
extern volatile uint64_t native_legacy_copy_n, native_legacy_copy_last, native_legacy_copy_max, native_legacy_copy_sum;
extern volatile uint32_t native_legacy_transfer_calls, native_legacy_retirement_calls;
extern volatile int native_legacy_transfer_status;
extern volatile uint32_t hakios_copy_gpu[3];
void hakios_disp_pacing_line(unsigned shot);   // v39, LegacyDisplayProbe.cpp
}

void dispLine(unsigned s) {
    uint64_t freq = 0; __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    const uint64_t n = native_legacy_copy_n;
    const uint64_t toUs = freq ? freq : 1;
    const uint32_t f = (uint32_t)native_legacy_rej_surface[2];
    const char four[5] = {(char)((f >> 24) & 0x7f), (char)((f >> 16) & 0x7f), (char)((f >> 8) & 0x7f), (char)(f & 0x7f), 0};
    IOLog("K-disp: shot %u swaps accepted %u rejected %u (last reason %u, surface %llux%llu format %08x '%s' planes %llu) transfers %u (last status %#x) "
          "retires %u copies %llu (last %llu us, mean %llu us, max %llu us) render-server GPU work at copy end: pending %u idle %u unknown %u\n", s,
          native_legacy_swap_accepted_count, native_legacy_swap_rejected_count, native_legacy_rej_reason, native_legacy_rej_surface[0],
          native_legacy_rej_surface[1], f, f ? four : "", native_legacy_rej_surface[3], native_legacy_transfer_calls,
          (unsigned)native_legacy_transfer_status, native_legacy_retirement_calls, n, native_legacy_copy_last * 1000000 / toUs,
          n ? native_legacy_copy_sum / n * 1000000 / toUs : 0, native_legacy_copy_max * 1000000 / toUs, hakios_copy_gpu[0], hakios_copy_gpu[1],
          hakios_copy_gpu[2]);
    hakios_disp_pacing_line(s);   // v39
}

// v42 (reviewer v42 item 1): the display's write-combining scanout once it has taken the buffer over (drivers/GopFramebuffer board copy).
extern "C" volatile uintptr_t hakios_scanout_wc_va;
extern "C" volatile uint64_t hakios_flip_shown_off, native_gop_virtual;   // v52
extern "C" volatile uint64_t hakios_scanout_wc_pa;
extern "C" volatile uint32_t hakios_fb_phys_busy;
void fbThread(void *, wait_result_t) {
    // v23x run 1: ml_io_map of the whole 21 MB framebuffer panicked (kmem_alloc failed with 3, early boot); read the sampled
    // pixels one aligned 32-bit word at a time through the physical copy window instead.
    // v42: per shot, the physical window (Device attribute) or, after the display's take-over, its WC mapping of the same buffer.
    uintptr_t wc = 0;
    auto fbpx = [&wc](uint32_t x, uint32_t y) -> uint32_t {
        const uint64_t shownOff = hakios_flip_shown_off;   // v52: the flip shows the second LK buffer at times; its mapping is the presenter's (span)
        if (shownOff && native_gop_virtual) return *(volatile uint32_t *)((uintptr_t)native_gop_virtual + (uintptr_t)shownOff + (uintptr_t)y * FB_STRIDE + 4 * (uintptr_t)x);
        if (wc) return *(volatile uint32_t *)(wc + (uintptr_t)y * FB_STRIDE + 4 * (uintptr_t)x);
        return ml_phys_read_word((vm_offset_t)(FB_PHYS + y * FB_STRIDE + 4 * x));
    };
    const int offs[] = {-10, 3, 15, 60, 117, 123, 135, 200, 300};
    char line[3 * 48 + 1];
    for (unsigned s = 0; s < sizeof offs / sizeof offs[0]; s++) {
        const int64_t at = (int64_t)synth_s + offs[s];
        if (at < 0) continue;
        if (fbshot > 1 && !((fbshot >> s) & 1)) continue;   // v36b: hfb > 1 is a mask of the shots to take (bit s = shot s); hfb=1 = all, as before
        while ((int64_t)(uptime_us() / 1000000) < at) IOSleep(200);
        dispLine(s);   // v33
        // v42: announce a physical-path shot first, then look for the take-over (the take-over stores the VA, then waits for busy = 0).
        __atomic_store_n(&hakios_fb_phys_busy, 1u, __ATOMIC_SEQ_CST);
        wc = __atomic_load_n(&hakios_scanout_wc_va, __ATOMIC_SEQ_CST);
        if (wc && __atomic_load_n(&hakios_scanout_wc_pa, __ATOMIC_SEQ_CST) != FB_PHYS) wc = 0;   // another buffer: no alias, keep the window
        if (wc) __atomic_store_n(&hakios_fb_phys_busy, 0u, __ATOMIC_SEQ_CST);
        IOLog("K-fb: shot %u t=%llu ms (synth %+d s) %ux%u of %ux%u px0 %08x\n", s, uptime_us() / 1000, offs[s], SHOT_W, SHOT_H,
              FB_W, FB_H, fbpx(0, 0));
        for (uint32_t r = 0; r < SHOT_H; r++) {
            const uint32_t y = (2 * r + 1) * FB_H / (2 * SHOT_H);
            for (uint32_t half = 0; half < 2; half++) {
                char *o = line;
                for (uint32_t c = half * 48; c < half * 48 + 48; c++) {
                    const uint32_t x = (2 * c + 1) * FB_W / (2 * SHOT_W);
                    const uint32_t px = fbpx(x, y);
                    static const char hx[] = "0123456789abcdef";
                    *o++ = hx[(px >> 20) & 15]; *o++ = hx[(px >> 12) & 15]; *o++ = hx[(px >> 4) & 15];
                }
                *o = 0;
                IOLog("K-fb: s%u r%02u%c %s\n", s, r, half ? 'b' : 'a', line);
                IOSleep(3);
            }
        }
        IOLog("K-fb: shot %u end%s\n", s, wc ? " (WC mapping)" : "");
        // v97f: a zoomed shot (number s + 10) of the home screen's first widget: 96 x 60 samples 8 px apart from (400, 150), so
        // x 400..1167, y 150..629 of the 2944 x 1840 buffer; same row format, same pixel reads (aligned 32-bit loads), log only.
        IOLog("K-fb: shot %u t=%llu ms (synth %+d s) zoom 96x60 at 400,150 step 8\n", s + 10, uptime_us() / 1000, offs[s]);
        for (uint32_t r = 0; r < SHOT_H; r++) {
            const uint32_t y = 150 + 8 * r;
            for (uint32_t half = 0; half < 2; half++) {
                char *o = line;
                for (uint32_t c = half * 48; c < half * 48 + 48; c++) {
                    const uint32_t x = 400 + 8 * c;
                    const uint32_t px = fbpx(x, y);
                    static const char hx[] = "0123456789abcdef";
                    *o++ = hx[(px >> 20) & 15]; *o++ = hx[(px >> 12) & 15]; *o++ = hx[(px >> 4) & 15];
                }
                *o = 0;
                IOLog("K-fb: s%u r%02u%c %s\n", s + 10, r, half ? 'b' : 'a', line);
                IOSleep(3);
            }
        }
        IOLog("K-fb: shot %u end\n", s + 10);
        __atomic_store_n(&hakios_fb_phys_busy, 0u, __ATOMIC_SEQ_CST);   // v42
    }
}

void touchThread(void *, wait_result_t) {
    uint8_t buf[POINT_LEN], prev[POINT_LEN] = {0}, peek[THP_PEEK_LEN];
    int ids[10], xs[10], ys[10];
    unsigned last_count = 0, idle_polls = 0, status_hist[8] = {0}, thp_valid_count = 0, thp_last_counter = 0, thp_moves = 0;
    bool have_prev = false;
    uint64_t last_log = 0, last_summary = 0;
    IOLog("K-touch2: v23v report thread (poll GPIO9 every 5 ms, read every 100 ms regardless; %u-byte chunks; swap %u flipx %u "
          "flipy %u)\n", chunk_len, map_swap, map_flipx, map_flipy);
    last_ok_us = (uint32_t)uptime_us();
    const bool fw_running = firmware_bring_up();   // v23w: host download + boot (K-touch4)
    IOLog("K-touch4: firmware %s; report thread continues either way (raw log)\n", fw_running ? "RUNNING" : "NOT running");
    IOLog("K-touch4: SPI transfer retries %u (recovered %u)\n", bus_retries, bus_retry_ok);
    read_fwinfo();
    unsigned synth_done = 0, page_done = 0;
    for (;;) {
        IOSleep(5);
        if (synth_s && synth_done < 2 && uptime_us() / 1000000 >= synth_s + 120ull * synth_done) {
            synth_swipe(synth_done);
            synth_done = synth_done + 1;
            last_count = 0;
        }
        if (synth_s && page_n && synth_done >= 1 && page_done < page_n && uptime_us() / 1000000 >= synth_s + 10ull + page_done) {   // v59
            synth_page(page_done);
            page_done = page_done + 1;
            last_count = 0;
        }
        const bool irq = !((rd(gpio, 0x200) >> 9) & 1);   // GPIO9 low = report pending (vendor DT: falling edge)
        // Without the line going low, read every 100 ms anyway: a lift needs a final report, and if the line never moves the
        // changed-report dump still shows what the firmware writes.
        if (!irq && ++idle_polls < 20) continue;
        idle_polls = 0;
        if (irq) tb375fc_touch_live[5] = tb375fc_touch_live[5] + 1;
        if (!read_report(buf, peek, irq)) continue;
        tb375fc_touch_live[0] = tb375fc_touch_live[0] + 1;
        const unsigned n = tb375fc_touch_live[0];
        if (thp_valid(peek)) {
            thp_valid_count = thp_valid_count + 1;
            const unsigned c = peek[2] | (peek[3] << 8);
            if (c != thp_last_counter) thp_moves = thp_moves + 1;
            thp_last_counter = c;
        }
        // Raw dump: the first 20 reports in full (with the THP peek), then every report that differs from the previous one.
        bool changed = !have_prev;
        for (unsigned i = 0; i < POINT_LEN && !changed; i++) if (buf[i] != prev[i]) changed = true;
        if (n <= DUMP_FIRST) {if (take_lines(3, true)) dump_report(n, buf, peek, irq, true);}
        else if (changed && take_lines(2, false)) dump_report(n, buf, peek, irq, false);
        for (unsigned i = 0; i < POINT_LEN; i++) prev[i] = buf[i];
        have_prev = true;
        for (unsigned slot = 0; slot < 10; slot++) if (buf[6 * slot]) status_hist[buf[6 * slot] & 7] = status_hist[buf[6 * slot] & 7] + 1;

        bool fw_event = true;   // 0x77/0xFE patterns: the firmware's recovery/reset events, not points (nvt_fw_recovery)
        for (unsigned i = 0; i < 7; i++) if (buf[i] != 0x77) fw_event = false;
        unsigned count = 0;
        if (fw_event || buf[0] == 0xfe) {
            tb375fc_touch_live[6] = tb375fc_touch_live[6] + 1;
        } else {
            count = tb375fc_touch_decode(buf, sizeof buf, ids, xs, ys, 10);
        }
        if (count > last_count) tb375fc_touch_live[2] = tb375fc_touch_live[2] + (count - last_count);
        const uint64_t ns = uptime_us() * 1000;
        if ((count != last_count || ns - last_log > 100000000ull) && (count || last_count)) {   // decoded: on change, else 10/s
            int hx = 0, hy = 0;
            if (count) tb375fc_touch_map(xs[0], ys[0], map_swap, map_flipx, map_flipy, &hx, &hy);
            IOLog("K-touch2: %u finger(s) id %d x %d y %d -> hid %d,%d\n", count, count ? ids[0] : 0, count ? xs[0] : 0,
                  count ? ys[0] : 0, hx, hy);
            last_log = ns;
        }
        tb375fc_touch_live[4] = count;
        if (count || last_count) publish(ids, xs, ys, count);
        last_count = count;
        if (ns - last_summary > 10000000000ull) {
            last_summary = ns;
            IOLog("K-touch3: reports %u irq %u contacts %u frames %u hid %u spi-err %u (recovered %u failed %u) fw-ev %u dumped %u "
                  "dropped %u status[0..7] %u %u %u %u %u %u %u %u thp valid %u moves %u\n", tb375fc_touch_live[0],
                  tb375fc_touch_live[5], tb375fc_touch_live[2], tb375fc_touch_live[3], native_touch_hid_reports,
                  tb375fc_touch_live[1], err_recovered, err_failed, tb375fc_touch_live[6], dump_lines, dump_dropped, status_hist[0],
                  status_hist[1], status_hist[2], status_hist[3], status_hist[4], status_hist[5], status_hist[6], status_hist[7],
                  thp_valid_count, thp_moves);
        }
    }
}
}  // namespace

extern "C" void tb375fc_touch_probe(void) {
    unsigned enabled = 0;
    PE_parse_boot_argn("hakios-touch", &enabled, sizeof enabled);
    if (enabled < 1 || enabled > 3 || tb375fc_touch_stats[0]) return;
    PE_parse_boot_argn("hakios-touch-swap", &map_swap, sizeof map_swap);
    PE_parse_boot_argn("hakios-touch-flipx", &map_flipx, sizeof map_flipx);
    PE_parse_boot_argn("hakios-touch-flipy", &map_flipy, sizeof map_flipy);
    PE_parse_boot_argn("hakios-touch-chunk", &chunk_len, sizeof chunk_len);
    PE_parse_boot_argn("htsyn", &synth_s, sizeof synth_s);
    PE_parse_boot_argn("htpg", &page_n, sizeof page_n);   // v59
    PE_parse_boot_argn("hfb", &fbshot, sizeof fbshot);
    PE_parse_boot_argn("htdump", &dump_total_lines, sizeof dump_total_lines);   // v36b
    if (chunk_len < 1 || chunk_len > FIFO_BYTES - 2) chunk_len = 24;
    spi = (volatile uint32_t *)ml_io_map(SPI2_PHYS, 0x1000);
    perao = (volatile uint32_t *)ml_io_map(PERAO_PHYS, 0x1000);
    gpio = (volatile uint32_t *)ml_io_map(GPIO_PHYS, 0x1000);
    iocfg = (volatile uint32_t *)ml_io_map(IOCFG_TM_PHYS, 0x1000);
    eint = (volatile uint32_t *)ml_io_map(EINT_N_PHYS, 0x1000);
    if (!spi || !perao || !gpio || !iocfg || !eint) {IOLog("K-touch0: ml_io_map failed\n"); tb375fc_touch_stats[0] = -1; return;}
    tb375fc_touch_stats[0] = 1;
    IOLog("K-touch0: HakiOS v25 touch (stage 0/1 read-only; the report thread host-downloads the firmware to SRAM first)\n");
    stage0();
    pins_ready();
    tb375fc_touch_stats[0] = 2;
    // Stage 1: trim id (0x1FB104, 6 bytes) and cascade flag (0x1FB12C, 1 byte), each tried 3 times.
    uint8_t id[6] = {0};
    int rc = -9;
    for (unsigned attempt = 0; attempt < 3 && rc; attempt++) {
        rc = nvt_read(0x1FB104, id, sizeof id);
        if (rc) {tb375fc_touch_stats[1] = tb375fc_touch_stats[1] + 1; IOSleep(10);}
    }
    const bool matched = !rc && id[3] == 0x32 && id[4] == 0x65 && id[5] == 0x03;
    tb375fc_touch_stats[2] = matched;
    IOLog("K-touch1: trim id %02x %02x %02x %02x %02x %02x -> %s%s\n", id[0], id[1], id[2], id[3], id[4], id[5],
          matched ? "NT36532 family" : "no match", matched && id[0] == 0x0e ? " (E variant)" : "");
    uint8_t casc = 0;
    if (!nvt_read(0x1FB12C, &casc, 1)) {
        tb375fc_touch_stats[3] = (casc & 1) == 0;
        IOLog("K-touch1: ENB_CASC 0x%02x -> %s\n", casc, (casc & 1) ? "single chip map" : "cascade map");
    }
    uint8_t ev[8] = {0};
    if (!nvt_read(0x125800, ev, sizeof ev)) IOLog("K-touch1: event buffer 0x125800 first 8 bytes read (firmware state)\n");
    tb375fc_touch_stats[0] = 3;
    IOLog("K-touch1: done (spi errors %d)\n", tb375fc_touch_stats[1]);
    IOLog("K-touch0: map swap %u flipx %u flipy %u; synth %u s; fbshot %u\n", map_swap, map_flipx, map_flipy, synth_s, fbshot);
    if (fbshot && synth_s) {
        thread_t fbt = nullptr;
        if (kernel_thread_start(fbThread, nullptr, &fbt) == KERN_SUCCESS) thread_deallocate(fbt);
        else IOLog("K-fb: kernel_thread_start failed\n");
    }
    if (enabled >= 2 && matched) {   // stage 2 (+3: the HID device is published by SiriusHidProbe.cpp for hakios-touch=3)
        thread_t thread = nullptr;
        if (kernel_thread_start(touchThread, nullptr, &thread) == KERN_SUCCESS) {thread_deallocate(thread); tb375fc_touch_stats[0] = 4;}
        else IOLog("K-touch2: kernel_thread_start failed\n");
        thread = nullptr;
        if (kernel_thread_start(freezeThread, nullptr, &thread) == KERN_SUCCESS) thread_deallocate(thread);   // v59
        else IOLog("K-z5: kernel_thread_start failed\n");
        thread = nullptr;
        if (kernel_thread_start(stallThread, nullptr, &thread) == KERN_SUCCESS) thread_deallocate(thread);   // v89
        else IOLog("K-stall: kernel_thread_start failed\n");
        thread = nullptr;
        if (kernel_thread_start(hitchThread, nullptr, &thread) == KERN_SUCCESS) thread_deallocate(thread);   // v91
        else IOLog("K-ht: kernel_thread_start failed\n");
    } else if (enabled >= 2) {
        IOLog("K-touch2: not started (chip id did not match)\n");
    }
}
