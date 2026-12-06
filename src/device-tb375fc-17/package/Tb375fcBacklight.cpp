// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS: panel brightness for the TB375FC (notes/display/backlight-plan.md). Default off.
//   hakios-backlight=1   map the display PWM and log its registers; write nothing, publish nothing
//   hakios-backlight=2   control the panel: publish the AppleARMBacklight service CoreBrightness drives
//   hakios-bl-level=N    (mode 2) level 0..4095 to show from the start instead of the one LK set
//
// Hardware (buntOS TB375FC kernel/tb375fc, dts backlight + patches 0154/0155, device-verified there; bringup-checklist.md 9.5): the
// brightness is the duty of the SoC's display PWM, disp_pwm0 at 0x1100e000 (GPIO131), which dims the two SGM37604A LED drivers together.
// LK sets those drivers up (I2C code x PWM mode) and starts the PWM at about 25 kHz; DCS 0x51 does nothing on this panel. So this is one
// MMIO register, no DSI command, no I2C and no clock vote. Registers are those of the mediatek,mt8183-disp-pwm of Linux
// pwm-mediatek-disp.c: DISP_PWM_EN 0x00 bit 0, CON0 0x18 (clock divider), CON1 0x1c (period [11:0], high width [28:16]). Only the high
// width is written: the period and the divider stay as LK left them, and nothing is written if LK left the PWM off.
//
// Reused (DRIVER_PROVENANCE.md), UniXNU-sheng AppleARMBacklight.cpp (BSD-2-Clause-Patent): the service side, unchanged in behaviour: the
// AppleARMBacklight impersonation (vtable copy, non-PAC), IODisplayParameters / marketing table / calibration properties, setProperties
// handling of "brightness"+"FadePeriod" and "brightness-nits", the work-loop request timer and the 16 ms fade. The GENI I2C engines,
// lid and sleep parts are left out. Own: the PWM backend.
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>   // v80 (review): IOService::getPlatform() needs the full class
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSSymbol.h>
#include <mach/kmod.h>
#include <pexpert/pexpert.h>

extern "C" int proc_selfpid(void);
extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
// [0] stage (1 class registered, 2 PWM mapped, 3 published as AppleARMBacklight, 4 published only; negative: step that failed),
// [1] brightness requests, [2] last level written, [3] EN, [4] CON0, [5] CON1 at start, [6] fade steps, [7] mode
extern "C" {volatile int32_t tb375fc_backlight_stats[8];}

namespace {
constexpr uint64_t kPwmPhys = 0x1100e000;
constexpr uint32_t kEn = 0x00, kCon1 = 0x1c, kPeriodMask = 0xfff, kHighShift = 16, kHighMask = 0x1fffu << 16;
constexpr uint32_t kMaxLevel = 4095, kMinLit = 5;   // 5 of 4095 is buntOS level 1 and about stock's minimum (4)
constexpr uint32_t kMinNits = 2, kMidNits = 140, kMaxNits = 500;   // the scale of the slider, not measured (as sheng)
constexpr uint32_t kStepMs = 16;
volatile uint32_t *gPwm;
// The newest request: goal << 16 | fade milliseconds, bit 63 while the work loop has not taken it.
volatile uint64_t gRequest;

uint32_t rd(uint32_t reg) {return gPwm[reg / 4];}
// Duty for a level, on the period LK set: the high width, 0 for level 0 and the full period for the top level.
unsigned gWriteLogs;
void writeLevel(uint32_t level, bool force = false) {
    const uint32_t con1 = rd(kCon1), period = con1 & kPeriodMask;
    if (!(rd(kEn) & 1) || !period) {   // LK left the PWM off or unconfigured: nothing to scale to, write nothing
        if (gWriteLogs < 80) {gWriteLogs = gWriteLogs + 1; IOLog("HakiOS backlight: level %u NOT written (EN %u period %u)\n", level, rd(kEn) & 1, period);}
        return;
    }
    if (level > kMaxLevel) level = kMaxLevel;
    const uint32_t high = (uint32_t)(((uint64_t)level * period + kMaxLevel / 2) / kMaxLevel);
    const uint32_t value = (con1 & ~kHighMask) | (high << kHighShift);
    gPwm[kCon1 / 4] = value;
    __asm__ volatile("dsb sy" ::: "memory");
    tb375fc_backlight_stats[2] = (int32_t)level;
    const uint32_t back = rd(kCon1);   // v81: one read back of what the block holds now (bounded: a register read)
    if (force || gWriteLogs < 60) {
        gWriteLogs = gWriteLogs + 1;
        IOLog("HakiOS backlight: wrote level %u (high %u of period %u): CON1 %08x -> %08x, readback %08x%s\n", level, high, period, con1, value, back,
              back == value ? "" : " (MISMATCH)");
    }
}
uint32_t readLevel() {
    const uint32_t con1 = rd(kCon1), period = con1 & kPeriodMask;
    return period ? (uint32_t)(((uint64_t)((con1 & kHighMask) >> kHighShift) * kMaxLevel + period / 2) / period) : kMaxLevel / 2;
}
}  // namespace

class Tb375fcBacklight : public IOService {
    OSDeclareDefaultStructors(Tb375fcBacklight)
    IOWorkLoop *loop = nullptr;
    IOTimerEventSource *fade = nullptr, *request = nullptr, *periodic = nullptr;
    uint32_t level = 0, from = 0, to = 0;
    uint64_t fadeStart = 0, period = 0;   // v80 (review): not "start", which hides IOService::start

    static uint64_t now() {return mach_absolute_time();}
    // Both take the owner by static cast: impersonate() makes OSDynamicCast to this class fail (as in ShengBacklight).
    static void fadeStep(OSObject *owner, IOTimerEventSource *sender) {
        Tb375fcBacklight *self = static_cast<Tb375fcBacklight *>(owner);
        if (!self) return;
        const uint64_t elapsed = now() - self->fadeStart;
        uint32_t next = self->to;
        if (elapsed < self->period)
            next = (uint32_t)((int64_t)self->from + ((int64_t)self->to - (int64_t)self->from) * (int64_t)elapsed / (int64_t)self->period);
        if (next != self->level) {writeLevel(next, next == self->to); self->level = next; tb375fc_backlight_stats[6] = tb375fc_backlight_stats[6] + 1;}
        if (next != self->to) sender->setTimeoutMS(kStepMs);
    }
    // v81: every 30 s what the PWM block holds (20 lines at most): iPadOS may have set its own brightness since
    static void periodicFired(OSObject *owner, IOTimerEventSource *sender) {
        Tb375fcBacklight *self = static_cast<Tb375fcBacklight *>(owner);
        static unsigned lines;
        if (!self) return;
        if (lines < 20) {
            lines = lines + 1;
            IOLog("HakiOS backlight: 30 s: EN %u CON1 %08x = level %u of %u (last written %d, requests %d, goal %u)\n", rd(kEn) & 1, rd(kCon1), readLevel(), kMaxLevel,
                  tb375fc_backlight_stats[2], tb375fc_backlight_stats[1], self->to);
        }
        sender->setTimeoutMS(30000);
    }
    static void requestFired(OSObject *owner, IOTimerEventSource *) {
        Tb375fcBacklight *self = static_cast<Tb375fcBacklight *>(owner);
        const uint64_t r = __atomic_exchange_n(&gRequest, 0ull, __ATOMIC_ACQUIRE);
        if (!self || !(r >> 63)) return;
        self->fade->cancelTimeout();
        self->from = self->level;
        self->to = (uint32_t)(r >> 16) & 0xffff;
        self->fadeStart = now();
        nanoseconds_to_absolutetime((uint64_t)((uint32_t)r & 0xffff) * NSEC_PER_MSEC, &self->period);
        fadeStep(self, self->fade);
    }
    // AppleARMBacklight impersonation, ShengBacklight::impersonate(): the vtable is copied and getMetaClass (slot 7) answers that
    // metaclass, which is what IOObjectConformsTo and the sandbox look at. Non-PAC kernels only (board.toml: xnu-10063, no PAC).
    static inline const OSMetaClass *gAppleClass = nullptr;
    static const OSMetaClass *appleMetaClass(const OSMetaClassBase *) {return gAppleClass;}
    bool impersonate() {
#if __has_feature(ptrauth_calls)
        return false;
#else
        enum {kSlots = 320, kGetMetaClass = 7};
        const OSSymbol *name = OSSymbol::withCString("AppleARMBacklight");
        gAppleClass = name ? OSMetaClass::getMetaClassWithName(name) : nullptr;
        OSSafeReleaseNULL(name);
        if (!gAppleClass) return false;
        uintptr_t *copy = static_cast<uintptr_t *>(IOMalloc(kSlots * sizeof(uintptr_t)));
        if (!copy) return false;
        memcpy(copy, *reinterpret_cast<uintptr_t **>(this), kSlots * sizeof(uintptr_t));
        copy[kGetMetaClass] = reinterpret_cast<uintptr_t>(&appleMetaClass);
        __asm__ volatile("dmb ish" ::: "memory");
        *reinterpret_cast<uintptr_t **>(this) = copy;
        return true;
#endif
    }
    void publish(uint32_t value) {
        OSDictionary *brightness = OSDictionary::withCapacity(3), *milli = OSDictionary::withCapacity(3), *parameters = OSDictionary::withCapacity(2);
        OSNumber *min = OSNumber::withNumber(0ULL, 32), *max = OSNumber::withNumber(kMaxLevel, 32), *cur = OSNumber::withNumber(value, 32);
        OSNumber *minMilli = OSNumber::withNumber(kMinNits * 1000ULL, 32), *maxMilli = OSNumber::withNumber(kMaxNits * 1000ULL, 32);
        OSNumber *curMilli = OSNumber::withNumber((uint64_t)value * kMaxNits * 1000 / kMaxLevel, 32);
        if (brightness && milli && parameters && min && max && cur && minMilli && maxMilli && curMilli) {
            brightness->setObject("min", min); brightness->setObject("max", max); brightness->setObject("value", cur);
            milli->setObject("min", minMilli); milli->setObject("max", maxMilli); milli->setObject("value", curMilli);
            parameters->setObject("brightness", brightness);
            parameters->setObject("BrightnessMilliNits", milli);
            setProperty("IODisplayParameters", parameters);
        }
        OSSafeReleaseNULL(min); OSSafeReleaseNULL(max); OSSafeReleaseNULL(cur); OSSafeReleaseNULL(minMilli); OSSafeReleaseNULL(maxMilli);
        OSSafeReleaseNULL(curMilli); OSSafeReleaseNULL(brightness); OSSafeReleaseNULL(milli); OSSafeReleaseNULL(parameters);
    }
    // sheng publishCalibration(): CoreBrightness fails without the marketing table (equally spaced slider samples, signed 16.16 nits).
    void publishCalibration() {
        const int32_t table[] = {(int32_t)(kMinNits << 16), (int32_t)(kMidNits << 16), (int32_t)(kMaxNits << 16)};
        if (OSData *d = OSData::withBytes(table, sizeof table)) {setProperty("backlight-marketing-table", d); d->release();}
        if (OSData *d = OSData::withBytes(&table[2], sizeof table[2])) {setProperty("LmaxProduct", d); d->release();}
        const struct {const char *key; uint32_t nits;} products[] = {{"LminProduct", kMinNits}, {"LmidProduct", kMidNits}};
        for (const auto &p : products) if (OSNumber *n = OSNumber::withNumber(p.nits, 32)) {setProperty(p.key, n); n->release();}
        OSDictionary *calibration = OSDictionary::withCapacity(6);
        if (!calibration) return;
        const struct {const char *key; uint32_t nits;} fields[] = {{"lMinProduct", kMinNits}, {"lMidProduct", kMidNits}, {"lMaxProduct", kMaxNits},
                                                                   {"lMinPanel", kMinNits}, {"lMidPanel", kMidNits}, {"lMaxPanel", kMaxNits}};
        for (const auto &f : fields) if (OSNumber *n = OSNumber::withNumber((uint64_t)f.nits << 16, 32)) {calibration->setObject(f.key, n); n->release();}
        // The three LED-current keys CoreBrightness (iOS 17.7.11 21H461, CoreBrightness __text 0x1b62ad248..0x1b62ad2e4) reads from this dictionary
        // with no null check: CFDictionaryGetValue, then CFNumberGetValue(value, kCFNumberFloatType) and a division by 65536. A missing one is
        // CFNumberGetValue(NULL), the backboardd null read at pc 0x187e7fb34 (v83, v85e). Signed 16.16 mA: buntOS dts says 21.4 mA a string
        // at full duty (LK's SGM37604A setting), the mid point is the current of kMidNits (current follows the duty, the light follows the
        // current), and the hardware limit is the full-duty current.
        const struct {const char *key; uint32_t milliAmps16;} currents[] = {
            {"current-for-max-backlight", 21 * 65536 + 26214}, {"current-for-mid-backlight", (21 * 65536 + 26214) / kMaxNits * kMidNits},
            {"hardware-max-current-limit", 21 * 65536 + 26214}};
        for (const auto &c : currents) if (OSNumber *n = OSNumber::withNumber((uint64_t)c.milliAmps16, 32)) {calibration->setObject(c.key, n); n->release();}
        setProperty("backlight-calibration-parameters", calibration);
        calibration->release();
    }
public:
    bool startBacklight(uint32_t initial) {
        loop = IOWorkLoop::workLoop();
        fade = IOTimerEventSource::timerEventSource(this, &Tb375fcBacklight::fadeStep);
        request = IOTimerEventSource::timerEventSource(this, &Tb375fcBacklight::requestFired);
        periodic = IOTimerEventSource::timerEventSource(this, &Tb375fcBacklight::periodicFired);
        if (!loop || !fade || !request || !periodic || loop->addEventSource(fade) || loop->addEventSource(request) || loop->addEventSource(periodic)) return false;
        periodic->setTimeoutMS(30000);
        level = to = from = initial;
        IOLog("HakiOS backlight: start: initial %u, the panel holds %u\n", initial, readLevel());
        if (initial != readLevel()) writeLevel(initial, true);
        uint32_t control = 1;
        PE_parse_boot_argn("backlight-control", &control, sizeof control);
        // hbl-pub: bitmask that leaves parts of the registry face out, to find which one backboardd (CoreBrightness) crashes on (v83: with
        // everything published, backboardd dies with a null read at the same pc every ~15 s and the home screen never comes).
        //   1 no AppleARMBacklight impersonation   2 no backlight-control   4 no marketing table / calibration   8 no IODisplayParameters
        //   16 no force-brightness-control (UniXNU-sheng sets it, macOS reads it)
        // 1 or 2 alone make CoreBrightness ignore the service (the PWM then keeps the boot level); 0 is the full sheng face.
        unsigned pub = 0;
        PE_parse_boot_argn("hbl-pub", &pub, sizeof pub);
        PE_parse_boot_argn("hbp", &pub, sizeof pub);   // short name (the 1000 B budget)
        const bool impersonated = control == 1 && !(pub & 1) && impersonate();
        if (impersonated) {
            // backboardd's sandbox profile refuses FadePeriod; UniXNU's zzwb patch lets a service grant its own processes.
            setProperty("NativeSandboxGrantProcess", "backboardd,WindowServer,corebrightnessd");
            if (!(pub & 2)) setProperty("backlight-control", true);
            if (!(pub & 16)) {   // ShengBacklight::publishFirst(): macOS BrightnessControl wants a 1-byte non-zero OSData; iOS ignores it
                const uint8_t force = 1;
                if (OSData *data = OSData::withBytes(&force, sizeof force)) {setProperty("force-brightness-control", data); data->release();}
            }
        }
        if (!(pub & 4)) publishCalibration();
        if (!(pub & 8)) publish(level);
        IOLog("HakiOS backlight: registry face pub=%u impersonated %d (1 plain class, 2 no backlight-control, 4 no calibration, 8 no IODisplayParameters, 16 no force)\n", pub, impersonated);
        registerService();
        tb375fc_backlight_stats[0] = impersonated ? 3 : 4;
        return true;
    }
    // Level for signed 16.16 nits through the marketing table (the same three points publishCalibration() publishes, in nits): linear
    // between them in nits, because the LED current follows the duty and the light follows the current. Never off: zero, negative or
    // below the first point is the lowest visible level (v85a-d: a nits value <= 0 sent at boot made level 0, a dark panel). Only
    // hbl-off=1 lets a request reach 0.
    static uint32_t levelForNits(int32_t fixed) {
        static const uint32_t nits[3] = {kMinNits, kMidNits, kMaxNits};
        static const uint32_t levels[3] = {kMinLit, (uint32_t)((uint64_t)kMidNits * kMaxLevel / kMaxNits), kMaxLevel};
        if (fixed <= (int32_t)(nits[0] << 16)) return fixed <= 0 && allowOff() ? 0 : kMinLit;
        for (unsigned i = 1; i < 3; ++i) {
            const uint64_t hi = (uint64_t)nits[i] << 16;
            if ((uint64_t)fixed <= hi) {
                const uint64_t lo = (uint64_t)nits[i - 1] << 16;
                return levels[i - 1] + (uint32_t)(((uint64_t)fixed - lo) * (levels[i] - levels[i - 1]) / (hi - lo));
            }
        }
        return kMaxLevel;
    }
    // hbl-off=1: a request for zero may switch the LEDs off (sleep). Default no: a panel that stays dark cannot be recovered by touch.
    static bool allowOff() {static int v = -1; if (v < 0) {unsigned a = 0; PE_parse_boot_argn("hbl-off", &a, sizeof a); v = a == 1;} return v;}
    // Whoever opens a connection to the service (IOServiceOpen): logged with its type, then refused as the default does. A null read
    // after a failed open would show up here (v83 diagnosis); the first 20 are logged.
    IOReturn newUserClient(task_t owningTask, void *securityID, UInt32 type, OSDictionary *properties, IOUserClient **handler) override {
        static unsigned opens;
        if (opens < 20) {opens = opens + 1; IOLog("HakiOS backlight: newUserClient type %u from pid %d\n", (unsigned)type, proc_selfpid());}
        return IOService::newUserClient(owningTask, securityID, type, properties, handler);
    }
    IOReturn setProperties(OSObject *properties) override {
        OSDictionary *d = OSDynamicCast(OSDictionary, properties);
        if (!d) return kIOReturnBadArgument;
        uint32_t goal;
        uint64_t ms = 0;
        if (OSNumber *nits = OSDynamicCast(OSNumber, d->getObject("brightness-nits"))) {
            // Zero or less is not a brightness: iPadOS sends it at start-up and for a dark display. Keep what the panel shows
            // (v85f: level 5 from a raw 0 left the panel nearly black until the next request). hbl-off=1 takes it as level 0.
            if ((int32_t)nits->unsigned32BitValue() <= 0 && !allowOff()) {
                static unsigned ignored;
                if (ignored < 20) {ignored = ignored + 1; IOLog("HakiOS backlight: brightness-nits %d ignored, level stays %u\n", (int)nits->unsigned32BitValue(), level);}
                return kIOReturnSuccess;
            }
            goal = levelForNits((int32_t)nits->unsigned32BitValue());
        } else if (OSNumber *b = OSDynamicCast(OSNumber, d->getObject("brightness"))) {
            OSNumber *fadePeriod = OSDynamicCast(OSNumber, d->getObject("FadePeriod"));   // 16.16 seconds
            const int32_t r = (int32_t)b->unsigned32BitValue();
            goal = r <= 0 ? (allowOff() ? 0 : kMinLit) : (uint32_t)r > kMaxLevel ? kMaxLevel : (uint32_t)r < kMinLit ? kMinLit : (uint32_t)r;
            ms = fadePeriod ? ((uint64_t)fadePeriod->unsigned32BitValue() * 1000) >> 16 : 0;
            if (ms > 5000) ms = 5000;
        } else {
            static unsigned others;
            if (others < 20) {others = others + 1; IOLog("HakiOS backlight: setProperties without brightness (%u keys)\n", d->getCount());}
            return kIOReturnSuccess;
        }
        tb375fc_backlight_stats[1] = tb375fc_backlight_stats[1] + 1;
        {
            static unsigned requests;
            if (requests < 100) {
                requests = requests + 1;
                OSNumber *raw = OSDynamicCast(OSNumber, d->getObject("brightness-nits") ? d->getObject("brightness-nits") : d->getObject("brightness"));
                IOLog("HakiOS backlight: request #%d: goal level %u over %llu ms (%s, raw %d)\n", tb375fc_backlight_stats[1], goal, ms,
                      d->getObject("brightness-nits") ? "brightness-nits" : "brightness", raw ? (int)raw->unsigned32BitValue() : 0);
            }
        }
        // Handed to the work loop by a timer, never waited for (sheng int-277: runAction here blocks backboardd's brightness thread).
        __atomic_store_n(&gRequest, 1ull << 63 | (uint64_t)goal << 16 | ms, __ATOMIC_RELEASE);
        request->setTimeoutUS(1);
        publish(goal);
        return kIOReturnSuccess;
    }
};
OSDefineMetaClassAndStructors(Tb375fcBacklight, IOService)

extern kmod_info_t g_kernel_kmod_info;
extern "C" void tb375fc_backlight_static_init(void) __asm__("__GLOBAL__sub_I_Tb375fcBacklight.cpp");

// Called once from LegacyDisplayProbe.cpp's late probe, like tb375fc_battery_probe(): registers this file's class with the kernel's
// module (preModLoad, the static initializer, postModLoad), maps the PWM, then creates the service.
extern "C" void tb375fc_backlight_probe(void) {
    unsigned mode = 0, initial = ~0u;
    PE_parse_boot_argn("hakios-backlight", &mode, sizeof mode);
    PE_parse_boot_argn("hbl", &mode, sizeof mode);   // v81: short name (the 1000 B budget)
    PE_parse_boot_argn("hakios-bl-level", &initial, sizeof initial);
    PE_parse_boot_argn("hbll", &initial, sizeof initial);   // v81: short name
    {unsigned x = 0; PE_parse_boot_argn("hbx", &x, sizeof x); if (x == 1) {mode = 2; initial = 1000;}}   // v81b: one 6 B arg for mode 2 + level 1000 (+ gauge)
    if (mode < 1 || mode > 2 || tb375fc_backlight_stats[0]) return;
    tb375fc_backlight_stats[7] = (int32_t)mode;
    gPwm = (volatile uint32_t *)ml_io_map(kPwmPhys, 0x1000);
    if (!gPwm) {tb375fc_backlight_stats[0] = -1; IOLog("HakiOS backlight: ml_io_map(disp_pwm0) failed\n"); return;}
    {   // v80 (review): the clock gates the PWM sits behind, read only and logged (pericfg_ao 0x11036010 bit 10, topckgen CLK_CFG_7 0x10000080 bit 15; set = gated)
        volatile uint32_t *peri = (volatile uint32_t *)ml_io_map(0x11036000, 0x1000), *top = (volatile uint32_t *)ml_io_map(0x10000000, 0x1000);
        IOLog("HakiOS backlight: pericfg_ao+0x10 %08x topckgen CLK_CFG_7 %08x PWM reg 0x80 %08x\n", peri ? peri[0x10 / 4] : 0xdeadbeefu, top ? top[0x80 / 4] : 0xdeadbeefu, rd(0x80));
    }
    tb375fc_backlight_stats[3] = (int32_t)rd(kEn);
    tb375fc_backlight_stats[4] = (int32_t)rd(0x18);
    tb375fc_backlight_stats[5] = (int32_t)rd(kCon1);
    tb375fc_backlight_stats[0] = 2;
    IOLog("HakiOS backlight: disp_pwm0 EN %08x CON0 %08x CON1 %08x (level %u of %u)\n", rd(kEn), rd(0x18), rd(kCon1), readLevel(), kMaxLevel);
    if (mode == 1) return;
    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
    if (!handle) {tb375fc_backlight_stats[0] = -10; return;}
    tb375fc_backlight_static_init();
    if (OSMetaClass::postModLoad(handle)) {tb375fc_backlight_stats[0] = -11; return;}
    Tb375fcBacklight *bl = OSTypeAlloc(Tb375fcBacklight);
    if (!bl || !bl->init() || !bl->attach(IOService::getPlatform()) ||
        !bl->startBacklight(initial <= kMaxLevel ? initial : readLevel())) {
        if (bl) bl->release();
        tb375fc_backlight_stats[0] = -12;
        return;
    }
    bl->release();   // the platform's attachment keeps it
    IOLog("HakiOS backlight: service published (stage %d)\n", tb375fc_backlight_stats[0]);
}
