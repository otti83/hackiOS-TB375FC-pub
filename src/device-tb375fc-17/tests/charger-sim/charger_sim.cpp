// Host test of the MT6375 charger write stage of package/Tb375fcBattery.cpp against a fake chip. Not part of the device build.
// Build and run: tests/charger-sim/run.sh   (SIM_LOG=1 prints the driver's log lines)
#define HAKIOS_HOST_TEST 1
#include <stdarg.h>
#include <stdlib.h>
#include "../../package/Tb375fcBattery.cpp"
#include <stdio.h>
#include <string.h>
void IODelay(unsigned) {}
void IOSleep(unsigned) {}
void IOLog(const char *f, ...) {if (getenv("SIM_LOG")) {va_list a; va_start(a, f); vprintf(f, a); va_end(a);}}

static uint8_t pmu[256], tcpc[256];
static int writes, readsDone, ignoreWriteReg = -1, failPmuReg = -1, failTcpcReg = -1, lieReg = -1, flipAtRead = -1, tcpcWrites;
static uint8_t lieValue, flipValue;
static uint8_t writeLog[64]; static int nWriteLog;
// The fake chip. TCPC 16-bit registers must be read from their low byte with two bytes (a high-byte start is an interface fault).
bool tb375fc_test_xfer(uint8_t addr, const uint8_t *w, unsigned wl, uint8_t *r, unsigned rl) {
    uint8_t *bank = addr == 0x34 ? pmu : addr == 0x4e ? tcpc : nullptr;
    if (!bank) return false;
    if (rl) {
        if (wl != 1) return false;
        readsDone++;
        if (readsDone == flipAtRead) tcpc[0x1d] = flipValue;
        if (addr == 0x34 && w[0] == failPmuReg) return false;
        if (addr == 0x4e && w[0] == failTcpcReg) return false;
        if (addr == 0x4e && rl == 2 && !(w[0] == 0x00 || w[0] == 0x02)) return false;
        if (addr == 0x4e && rl == 1 && (w[0] == 0x00 || w[0] == 0x02 || w[0] == 0x01 || w[0] == 0x03)) return false;   // IDs only as 16-bit reads
        if (rl > 2) return false;
        for (unsigned i = 0; i < rl; i++) r[i] = bank[w[0] + i];
        if (addr == 0x34 && w[0] == lieReg && rl == 1 && writes > 0) {r[0] = lieValue; lieReg = -1;}
        return true;
    }
    if (wl != 2) return false;
    if (addr != 0x34) {tcpcWrites++; return true;}
    writes++; if (nWriteLog < 64) writeLog[nWriteLog++] = w[0];
    if (w[0] != (uint8_t)ignoreWriteReg) bank[w[0]] = w[1];
    return true;
}
static int failures;
#define CHECK(c) do{ if(!(c)){printf("FAIL line %d: %s\n", __LINE__, #c); failures++;} }while(0)

static void reset() {
    memset(pmu, 0, sizeof pmu); memset(tcpc, 0, sizeof tcpc);
    pmu[0x00] = 0x72; pmu[0x20] = 0x03;                 // CHG_EN, BUCK_EN
    pmu[0x22] = aicrSel(500); pmu[0x26] = ichgSel(500); pmu[0x25] = 45; pmu[0x27] = 0x80; pmu[0x28] = 0x02; pmu[0x2a] = 0x00;   // CV 4.35 V, timer on, TE on, WDT off
    pmu[0x34] = 0x04; pmu[0xe0] = 0x01;                 // fast charge, PWR_RDY
    tcpc[0] = 0xcf; tcpc[1] = 0x29; tcpc[2] = 0x75; tcpc[3] = 0x63; tcpc[0x1a] = 0x0a; tcpc[0x1d] = 0x10 | 0x02; tcpc[0x1e] = 0x0c;  // Rp 1.5 A on CC1
    memset(&ctl, 0, sizeof ctl); writes = nWriteLog = tcpcWrites = readsDone = 0; ignoreWriteReg = failPmuReg = failTcpcReg = lieReg = flipAtRead = -1;
    chgMaxMa = 1500; chgIchgMa = 1000; memset((void *)tb375fc_charger_stats, 0, sizeof tb375fc_charger_stats);
}
static Sample good() {Sample s{}; s.soc = 50; s.mv = 3900; s.deciK = 2981; s.full = 9000; s.haveMv = s.haveTemp = true; return s;}
// What tick() does for level 2.
static void round(const Sample *g, bool gaugeRead = true) {
    Sample none{}; const Sample &s = g ? *g : none;
    chg_note_gauge(s, g != nullptr && gaugeRead);
    Chg c{};
    if (chg_read(&c) && c.idOk()) chg_control(c, g); else chg_invalidate();
}

int main() {
    Sample g = good();
    printf("1 Rp 1.5 A source: raise after two complete rounds, ILIM_EN kept, nothing else touched\n"); reset(); pmu[0x22] |= 0x80;
    round(&g); CHECK(writes == 0); round(&g);
    CHECK(pmu[0x22] == (0x80 | aicrSel(1500))); CHECK(pmu[0x26] == ichgSel(1000)); CHECK(pmu[0x25] == 45 && pmu[0x20] == 0x03 && pmu[0x2a] == 0 && pmu[0x27] == 0x80 && pmu[0x28] == 0x02);
    int w = writes; round(&g); CHECK(writes == w); CHECK(tcpcWrites == 0);
    printf("2 Rp 3 A source is still capped at 1500 mA; a lower cap wins\n"); reset(); tcpc[0x1d] = 0x10 | 0x03; round(&g); round(&g); CHECK(pmu[0x22] == aicrSel(1500));
    reset(); chgMaxMa = 900; round(&g); round(&g); CHECK(pmu[0x22] == aicrSel(900));
    printf("3 not qualified: no write at all\n");
    reset(); tcpc[0x1d] = 0x10 | 0x01; round(&g); round(&g); round(&g); CHECK(writes == 0);            // Rp default
    reset(); pmu[0xe0] = 0; round(&g); round(&g); CHECK(writes == 0);                                      // no VBUS at the charger
    reset(); tcpc[1] = 0x00; round(&g); round(&g); CHECK(writes == 0);                                     // wrong TCPC id
    reset(); tcpc[0x1d] = 0x02; round(&g); round(&g); CHECK(writes == 0);                                  // we do not show Rd
    reset(); tcpc[0x1d] = 0x10 | 0x02 | (0x02 << 2); round(&g); round(&g); CHECK(writes == 0);             // Rp on both pins
    reset(); tcpc[0x1d] = 0x10; round(&g); round(&g); CHECK(writes == 0);                                  // both open
    reset(); tcpc[0x1a] = 0x4a; round(&g); round(&g); CHECK(writes == 0);                                  // role not Rd/Rd
    reset(); tcpc[0x1e] = 0x00; round(&g); round(&g); CHECK(writes == 0);                                  // no VBUS at the TCPC
    reset(); tcpc[0x1e] = 0x04; round(&g); round(&g); CHECK(writes == 0);   // VBUS detection not enabled
    reset(); tcpc[0x1e] = 0x4c; round(&g); round(&g); CHECK(writes == 0);   // TCPC still initializing
    printf("3b the chip must be in the expected state; HZ, WDT and CV are never written\n");
    reset(); pmu[0x25] = 46; round(&g); round(&g); CHECK(writes == 0);                                     // CV above what the bootloader leaves
    reset(); pmu[0x28] = 0x00; round(&g); round(&g); CHECK(writes == 0);                                   // no termination
    reset(); pmu[0x27] = 0x00; round(&g); round(&g); CHECK(writes == 0);                                   // no safety timer
    reset(); pmu[0x2a] = 0x08; round(&g); round(&g); CHECK(writes == 0 && pmu[0x2a] == 0x08);              // watchdog enabled: reported, not touched
    reset(); pmu[0x20] = 0x0b; round(&g); round(&g); CHECK(writes == 0 && pmu[0x20] == 0x0b);              // HZ set: not cleared
    reset(); pmu[0x20] = 0x02; round(&g); round(&g); CHECK(writes == 0);                                   // CHG_EN off by somebody else: not turned on, no raise
    printf("4 wrong chip id: no write, even when hot\n"); reset(); pmu[0x00] = 0x12; Sample hot = good(); hot.deciK = 3300; round(&g); round(&g); round(&hot); CHECK(writes == 0);
    printf("5 hot battery: CHG_EN off, limits down; in the resume band: on again\n"); reset(); round(&g); round(&g); CHECK(pmu[0x22] == aicrSel(1500));
    round(&hot); CHECK(!(pmu[0x20] & 1)); CHECK(pmu[0x22] == aicrSel(500) && pmu[0x26] == ichgSel(500)); CHECK(pmu[0x20] == 0x02);
    Sample edge = good(); edge.deciK = 3175; round(&edge); CHECK(!(pmu[0x20] & 1));   // 44.4 C: not yet in the resume band
    round(&g); CHECK(pmu[0x20] & 1);
    printf("5b cold, high voltage, exactly 45 C / 0 C is fine\n"); reset(); Sample cold = good(); cold.deciK = 2700; round(&cold); CHECK(!(pmu[0x20] & 1));
    reset(); Sample hv = good(); hv.mv = 4460; round(&hv); CHECK(!(pmu[0x20] & 1));
    reset(); tcpc[0x1d] = 0x11; Sample t45 = good(); t45.deciK = 3181; round(&t45); CHECK(pmu[0x20] & 1 && writes == 0); t45.deciK = 2731; round(&t45); CHECK(writes == 0);
    printf("5c an unsafe value seen in a sample that failed elsewhere is carried to the next round that may write\n");
    reset(); Sample part = good(); part.mv = 4470; chg_note_gauge(part, false); CHECK(ctl.pendingStop); {Chg c0{}; chg_read(&c0); chg_control(c0, nullptr);} CHECK(!(pmu[0x20] & 1));
    reset(); Sample part2 = good(); part2.deciK = 3300; chg_note_gauge(part2, false); {Chg c0{}; failPmuReg = 0x28; CHECK(!chg_read(&c0)); failPmuReg = -1; chg_invalidate();} CHECK(writes == 0);
    {Chg c0{}; chg_read(&c0); chg_control(c0, nullptr);} CHECK(!(pmu[0x20] & 1));
    printf("6 gauge lost: three failed polls stop charging, even with a failed PMU round between\n"); reset();
    round(nullptr); failPmuReg = 0x28; round(nullptr); failPmuReg = -1; CHECK(writes == 0); round(nullptr); CHECK(!(pmu[0x20] & 1));
    printf("6b a good sample after a stop does not restart outside the band; inside the band it does\n"); Sample warm = good(); warm.deciK = 3176; round(&warm); CHECK(!(pmu[0x20] & 1)); round(&g); CHECK(pmu[0x20] & 1);
    printf("7 FAULT: no write at all, not even when hot, and it is remembered after the battery cools until VBUS is gone\n");
    reset(); pmu[0x34] = 0x08; round(&hot); CHECK(writes == 0); round(&g); round(&g); CHECK(writes == 0); pmu[0x34] = 0x04; round(&g); round(&g); CHECK(writes == 0);
    pmu[0xe0] = 0; round(&g); pmu[0xe0] = 1; round(&g); round(&g); CHECK(pmu[0x22] == aicrSel(1500));
    reset(); round(&g); round(&g); pmu[0x34] = 0x08; w = writes; round(&hot); CHECK(writes == w);
    printf("8 OTG boost / BATFET_DIS: no write at all\n"); reset(); pmu[0x34] = 0x0f; pmu[0x20] = 0x07; round(&g); round(&g); round(&hot); CHECK(writes == 0);
    reset(); pmu[0x20] = 0x43; round(&g); round(&g); round(&hot); CHECK(writes == 0);
    printf("9 a write that is ignored by the chip: latched, limits down\n"); reset(); ignoreWriteReg = 0x22; round(&g); round(&g); CHECK(ctl.latched); CHECK(pmu[0x26] == ichgSel(500) && pmu[0x22] == aicrSel(500));
    ignoreWriteReg = -1; int w2 = writes; round(&g); round(&g); CHECK(writes == w2);
    printf("9b a write that is committed but reads back wrong: latched, both limits down from a fresh read\n"); reset(); round(&g); lieReg = 0x22; lieValue = 0x00; round(&g);
    CHECK(ctl.latched); CHECK(pmu[0x22] == aicrSel(500) && pmu[0x26] == ichgSel(500));
    reset(); round(&g); lieReg = 0x26; lieValue = 0x00; round(&g); CHECK(ctl.latched); CHECK(pmu[0x22] == aicrSel(500) && pmu[0x26] == ichgSel(500));
    printf("10 TCPC read failure: no raise; a stop is still carried out\n"); reset(); failTcpcReg = 0x1d; round(&g); round(&g); round(&g); CHECK(writes == 0);
    reset(); failTcpcReg = 0x1d; round(&hot); CHECK(!(pmu[0x20] & 1));
    printf("11 a failed round between two good ones resets the qualification\n"); reset(); round(&g); failPmuReg = 0x28; round(&g); failPmuReg = -1; round(&g); CHECK(writes == 0); round(&g); CHECK(pmu[0x22] == aicrSel(1500));
    printf("12 the other CC pin at the same current starts the count again\n"); reset(); round(&g); tcpc[0x1d] = 0x10 | (0x02 << 2); round(&g); CHECK(writes == 0); round(&g); CHECK(pmu[0x22] == aicrSel(1500));
    printf("13 the source goes away between the second round and the write: checked again, no raise\n"); reset(); round(&g); flipAtRead = 19 * 2 + 18; flipValue = 0x10 | 0x01; round(&g); CHECK(writes == 0);
    printf("14 inherited limits above 500 mA with an unqualified source are lowered, ILIM_EN kept\n"); reset(); tcpc[0x1d] = 0x11; pmu[0x22] = 0x80 | aicrSel(1000); pmu[0x26] = ichgSel(1000); round(&g);
    CHECK(pmu[0x22] == (0x80 | aicrSel(500)) && pmu[0x26] == ichgSel(500));
    printf("15 chg_write refuses everything outside its list; chg_lower never raises\n"); reset();
    CHECK(!chg_write(0x25, 40)); CHECK(!chg_write(0x28, 0)); CHECK(!chg_write(0x27, 0)); CHECK(!chg_write(0x2a, 0x00)); CHECK(!chg_write(0x20, 0x43)); CHECK(!chg_write(0x20, 0x07));
    CHECK(!chg_write(0x22, aicrSel(1525))); CHECK(!chg_write(0x22, 0)); CHECK(!chg_write(0x26, ichgSel(1550))); CHECK(!chg_write(0x34, 0)); CHECK(writes == 0);
    CHECK(chg_write(0x22, aicrSel(1500))); CHECK(chg_write(0x26, ichgSel(1500)));
    reset(); pmu[0x22] = aicrSel(300); chg_lower(); CHECK(pmu[0x22] == aicrSel(300));
    printf("16 plugged out after a raise: limits back to 500 mA\n"); reset(); round(&g); round(&g); pmu[0xe0] = 0; round(&g); CHECK(pmu[0x22] == aicrSel(500) && pmu[0x26] == ichgSel(500));
    printf("17 an uncertain bus: no write, no restart\n"); reset(); round(&g); ctl.busBad = true; round(&g); CHECK(writes == 0); round(&hot); CHECK(writes == 0);
    printf("18 VID/PID are read as 16-bit registers from their own address (the fake rejects anything else)\n"); reset(); Chg c{}; CHECK(chg_read(&c)); CHECK(c.tcpcIdOk());
    printf("19 selectors: 500 mA=%u 1500 mA=%u, ichg 500=%u 1000=%u 1500=%u\n", aicrSel(500), aicrSel(1500), ichgSel(500), ichgSel(1000), ichgSel(1500));
    printf(failures ? "%d FAILURES\n" : "all passed\n", failures);
    return failures != 0;
}
