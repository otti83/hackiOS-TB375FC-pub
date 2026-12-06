# Screen brightness (backlight) plan — TB375FC

2026-12-03. Implementation: branch `backlight` of the device repository (worktree `/root/stage2/device-tb375fc-17-backlight`).
Not built or tested on the device yet.

## 1. Conclusion

Brightness is determined **not by the panel's DCS but by the duty of the SoC's display PWM (disp_pwm0)**. The LED drivers (two SGM37604A) have been configured by LK,
and both follow a single PWM line. So on the XNU side it is **just one MMIO register write**. No DSI command, no I2C, no clock operation is needed.

| Method | Verdict | Basis |
|---|---|---|
| DSI DCS 0x51 (NT36532) | does not work | buntOS 0155: "writing 0x51 does not change the screen". The stock tree and the LK log both use disp_pwm |
| External LED IC over I2C | not needed | The two SGM37604A (i2c13 and i2c3, address 0x36) are set by LK to the `I2C value x PWM` mode (0x11=0x75, code 0xdb6, 21.4 mA/string at 100 %) and keep it until power-off |
| MediaTek DISP_PWM | **adopted** | Confirmed on the real device in buntOS (changes uniformly, no flicker, off at 0, no light leakage) |

## 2. Registers

disp_pwm0: physical `0x1100e000`, size 0x1000, GPIO131, IRQ SPI 254. The clocks are topckgen DISP_PWM and the pericfg_ao DISP_PWM0 gate (left open by LK).
The register layout is the same as Linux's `mediatek,mt8183-disp-pwm` (the buntOS dts uses this as the fallback of the mt6897 compatible).

| Offset | Name | Content |
|---|---|---|
| 0x00 | DISP_PWM_EN | bit0 = enable |
| 0x18 | CON0 | clock divider [25:16] |
| 0x1c | CON1 | period [11:0], high width [28:16] |

- The period is 39380 ns in the buntOS dts (about 25.4 kHz); with a 104 MHz PWM clock, about 4095 counts. Levels are 0..4095 (the same as the maximum 4095 of buntOS's table).
- The driver writes **only the high width of CON1**. The period and divider stay as LK set them. If EN is 0 or the period is 0, nothing is written (a safeguard for the case where LK has not started the PWM).
- Guide for the default duty: LK sets about 1945/4095 (the comment in the buntOS dts).
- 0 turns the backlight off (iPadOS sends 0 when sleeping). The minimum while lit is 5/4095 (buntOS level 1, close to the stock minimum of 4).

## 3. Reuse sources (in DRIVER_POLICY order)

1. Same device: **buntOS TB375FC** (`/root/stage2/wireless/buntos-TB375FC/kernel/tb375fc`, the dts `backlight` node, patches 0154/0155, bringup-checklist section 9.5). All hardware facts come from here. The code is Linux, so on the XNU side only one register's worth is our own.
2. Same SoC: `hakios-xnu-kernel` (third_party/hakios, Qualcomm DSI DCS 0x51 method). It does not work on MT6897, so it is not adopted. Only the iOS-side key names are used as reference.
3. XNU: **UniXNU-sheng `package/AppleARMBacklight.cpp`** (`/root/stage2/upstream/UniXNU-sheng`, BSD-2-Clause-Patent; in sheng, manual dimming and sleep blackout work on iPadOS 17). The service side (the AppleARMBacklight impersonation, IODisplayParameters, marketing table, calibration, accepting `brightness` + `FadePeriod` and `brightness-nits`, the fade every 16 ms) is followed as is. GENI I2C, the lid and sleep notifications were removed.
4. UniXNU itself: `patches/xnu/zzwb-native-sandbox-grant-set-properties.patch` (already in the arm64 profile's series). The service's `NativeSandboxGrantProcess` allows backboardd to set FadePeriod.
5. Linux: the register definitions of `pwm-mediatek-disp.c`.

Provenance record (the line to add to DRIVER_PROVENANCE.md): "Brightness (v?)" | UniXNU-sheng `AppleARMBacklight.cpp` service part + buntOS TB375FC hardware facts | BSD-2-Clause-Patent | own: the PWM backend and the boot arguments. (The docs are being touched by another agent, so the addition has not been made yet.)

## 4. Driving from iPadOS

- Attach `Tb375fcBacklight` (IOService) to the platform. The class returns the metaclass of `AppleARMBacklight` (vtable copy, non-PAC only; the same as sheng. `IOObjectConformsTo` and the sandbox look at this).
- Published properties: `backlight-control=true`, `IODisplayParameters.brightness {min 0, max 4095, value}`, `BrightnessMilliNits`, `backlight-marketing-table` (3 points: 2/140/500 nit), `LmaxProduct` and others, `backlight-calibration-parameters`. **The nit values are unmeasured; they are slider graduations, not absolute luminance** (the same compromise as sheng).
- CoreBrightness sends `brightness` (level) + `FadePeriod` (16.16 seconds) with `setProperties` → received with an atomic variable + a work loop timer, which interpolates the level every 16 ms and writes it to the PWM. `setProperties` does not wait (a lesson from sheng, where backboardd's thread stopped).
- The level is proportional to nits, and so is the duty. Luminance is proportional to LED current = duty, so buntOS's CIE 1931 table is not needed on iPadOS (the curve is held by CoreBrightness's nit curve).
- Boot arguments (off by default):
  - `hakios-backlight=1`: only allocate the PWM and `IOLog` the registers. Writes nothing, publishes nothing.
  - `hakios-backlight=2`: control. Publish the service.
  - `hakios-bl-level=N` (0..4095): the level at start. If omitted, LK's duty is kept.
  - `backlight-control=0`: the same as sheng. Do not publish the AppleARMBacklight impersonation and `backlight-control`.
- Statistics `tb375fc_backlight_stats[8]`: [0] stage (2 allocated, 3 impersonation published, 4 normal published, negative is failure), [1] request count, [2] last level written, [3..5] EN/CON0/CON1 at start, [6] number of fade steps, [7] mode.

## 5. Risks

1. **DSI is not touched.** The risk of sending a DCS during the video stream does not exist with this method (this is the main reason not to use DCS).
2. **Clock / power gate**: if the pericfg_ao DISP_PWM0 gate is closed, reading its registers hangs the bus (buntOS's warning: touching a block whose power or clock is off hangs). Whether LK left it closed is unconfirmed. Countermeasure: first read only with `hakios-backlight=1` and check that it does not hang. If it hangs, an addition that opens the pericfg_ao clock gate first is needed (buntOS dts: `CLK_PERI_AO_DISP_PWM0`).
3. If **LK has not started the PWM**: if EN=0 / period 0, nothing is written (the brightness just does not change). In that case a small addition that sets CON0/CON1/EN ourselves is needed (Linux's config/enable procedure). Decide from the mode 1 log first.
4. `bls_debug` (0x80) and the commit register: in the mt8183 fallback there is no commit. If the stock MT6897 differs, writes may not take effect. Check with `stats[2]` in mode 2 and on the screen.
5. **No interference with GopFramebuffer/DSI** (different block, different registers). However, if only the LED is lit while the screen is black (for example while the panel power is off), light leaks. iPadOS sleep sends 0, so it turns off.
6. The impersonation (vtable rewrite) that assumes non-PAC is the same as sheng. On arm64e, `impersonate()` returns false and the service is published as a normal service (the slider may not work).
7. iPadOS 17's slider curve: if the 3-point nit table (2/140/500) does not match the real luminance, only the feel of the slider is off. If there are measurements, fix `kMaxNits` etc.
8. SM5109 (bias power supply) is a separate problem (in buntOS the voltage returns when switching off/on). It is unrelated to brightness.
9. Not built yet. It goes into `libNativeLegacyDisplay.late.a` as a `late` object, and `tb375fc_backlight_probe()` is called from the late probe in `LegacyDisplayProbe.cpp` (the same flow as Tb375fcBattery). The first task is to confirm that it compiles.

## 6. What is needed for testing

1. Merge the `backlight` branch into main (3 changes: new `package/Tb375fcBacklight.cpp`, 2 lines in `LegacyDisplayProbe.cpp`, 4 lines in `scripts/build-tb375fc-legacy-display.py`).
2. A normal build (with the reviewed procedure).
3. Stage A (payload only): add `hakios-backlight=1` to a boot menu entry. The log shows `HakiOS backlight: disp_pwm0 EN … CON1 …`. Pass if EN=1, CON1's period is around 4095, and `level` is around 1945.
4. Stage B: with `hakios-backlight=2 hakios-bl-level=1000`, does the screen get darker? Then does it get brighter at 4095? (MMIO check only)
5. Stage C: with nothing specified and only `=2`, the slider in the Settings app / Control Center, and the blackout on sleep. `stats[1]` increases and `[2]` follows.
6. Device power and recovery follow the usual procedure (the recovery entry only restores Android). The run ends automatically after 300 seconds.

## 2026-12-03 v83: stage 3 (service published) and the frozen UI (build agent's look at logs/stage2b-v83-run1)
- Facts: `service published (stage 3)` at boot, one forced write (CON1 07990fff -> 03e80fff, readback ok), 30 s readbacks all 1000, 0 iPadOS requests ever (no property set arrived).
- K-freeze dumps (2: backboardd no GPU submit 7183 ms at ~t=155 s, 26783 ms later) list only SpringBoard (2 threads: tid .. st 0x1 hint 2/0 running-ish, one blocked with event 0xfffffff5c8582e40, hint 15/0, pc 0): the dump has NO backboardd threads and no stacks, so it cannot show an IOConnect/IOKit wait. K-freeze would need backboardd's threads added (task name match) to say more.
- Not the cause: the written level (v80 mode 1 and v81c are fine; 0 requests means CoreBrightness never even set a property), the battery.
- Suspects to check on the next stage-3 build: the published AppleARMBacklight impostor matching something backboardd/CoreBrightness opens at ~150 s (no log of IOConnect open on our class: add an `newUserClient`/`open` log), and a missing method on the service answered by a block (IORegistry property reads with locks held in `setProperties`/`getProperty`). Mode 1 (read only, no service) is the safe default until then (v84).

## 7. Result of v83 and diagnosis of the backboardd crash (2026-12-03)

- In mode 2 (service published), backboardd keeps crashing about every 15 seconds with a null read at the same pc (v83 and v80b, 15 times each; `EL0 abort … esr=0x92000005 far=0x0`, pc 0x187e7fb34 after removing the slide, identical in both runs). The GPU submission stopping and the home screen not appearing are consequences of this restart loop. The K-freeze dump shows only SpringBoard; backboardd's threads do not appear.
- Where it crashes: in a working run (v81c), after the `f103` image it proceeds to the 2944x1840 framebuffer allocation and `IOMFB: default_fb_surface`. In a crashing run it does not get there and crashes before that. There are 0 brightness requests from iPadOS (`setProperties` was never called). That is, it is not a write; CoreBrightness finds the service during initialization and crashes reading what it sees.
- No difference from sheng was found (same probe position, same attributes, same impersonation, same sandbox grant). Only `force-brightness-control` (for macOS, but sheng always adds it) was missing. GopFramebuffer on the display side also has nothing that sheng lacks.
- Implementation (committed): the boot argument `hbp` (or `hbl-pub`) is a bit mask that removes published surfaces, allowing a bisection. 1 no impersonation, 2 no backlight-control, 4 no marketing table/calibration, 8 no IODisplayParameters, 16 no force-brightness-control. The default 0 publishes everything (with force just added). `newUserClient` is overridden to log who called IOServiceOpen and when.
- The deciding evidence: **ReportCrash's crash report** (backboardd's `.ips` on the Data volume, in `/private/var/mobile/Library/Logs/CrashReporter/` or near `/private/var/containers/.../Retired`). It states the crashing image and symbol directly. ReportCrash is running (exec pid 92). We want it included in the log collection.

## 8. Cause of the backboardd crash (2026-12-03, confirmed by disassembling CoreBrightness)

- The crash pc `0x187e7fb34` is CoreFoundation's `CF_IS_OBJC(typeID=22 CFNumber, obj=NULL)`, that is, `CFNumberGetValue(NULL, …)`.
- The caller is CoreBrightness's Display module configuration loading (`__text` 0x1b62acf00..0x1b62ae200, the `.17` of the 21H461 cache of iOS 17.7.11 21H461). From the `backlight-calibration-parameters` dictionary it reads the following 3, **without a null check**, with `CFDictionaryGetValue` → `CFNumberGetValue(float)`, divided by 65536: `current-for-max-backlight`, `current-for-mid-backlight`, `hardware-max-current-limit` (0x1b62ad248, 0x1b62ad28c, 0x1b62ad2c8). The following 6, lMaxProduct … lMinPanel, have the same form, and those are already published. `milliAmps2NitsScaleFactor`, `nits2mAmps*OrderCoef`, `digital-dimming-min-nits` and others have null checks (optional).
- If there is no dictionary at all (`hbp=4`), the whole loading is skipped, so it does not crash. If the dictionary exists but the 3 keys are missing (v83, v85e), it crashes. force-brightness-control is irrelevant (for macOS).
- Fix: add the 3 keys to the dictionary (signed 16.16 mA. The maximum and the limit are 21.4 mA; the middle is 5.99 mA, for the 140/500 nit point. The values come from the buntOS dts's 21.4 mA per string at 100 % duty).
- Requests with `brightness-nits` of 0 or below are ignored and the current level is kept (`hbl-off=1` allows 0).

## 9. Draft of the line for DRIVER_PROVENANCE.md (DRIVER_PROVENANCE.md itself is not edited)

| Item | Content |
|---|---|
| Function | Screen brightness (iPadOS slider, automatic dimming, sleep blackout) |
| Status | Confirmed on the real device (v87, everything published with `hbp=0`, no backboardd crash, the request `brightness` 2048 was written to the PWM and read back matching). Slider operation, sleep blackout, wake recovery, and the calibration values of nits and mA are unconfirmed |
| Reuse sources | **UniXNU-sheng** (`package/AppleARMBacklight.cpp`, BSD-2-Clause-Patent): the shape of the service (vtable copy impersonating AppleARMBacklight, `IODisplayParameters`, marketing table, calibration, accepting `brightness` + `FadePeriod` and `brightness-nits`, 16 ms fade). **buntOS TB375FC** (dts `backlight` node of `kernel/tb375fc`, patches 0154/0155, bringup-checklist section 9.5): hardware facts (disp_pwm0 `0x1100e000`, the two SGM37604A LED drivers follow the PWM as LK set them, DCS 0x51 does not work). **Linux** `pwm-mediatek-disp.c`: the register layout of `mediatek,mt8183-disp-pwm` (EN 0x00, CON1 0x1c). **UniXNU** `zzwb-native-sandbox-grant-set-properties.patch` (existing): allows backboardd to set FadePeriod |
| Not adopted | DSI DCS 0x51 (the method of `hakios-xnu-kernel`; does not work on MT6897's panel), an I2C driver for the external LED IC (not needed since LK's setting is kept) |
| Own | The PWM backend (writes only CON1's high width; period and divider stay as LK set them). Boot arguments `hbl`/`hakios-backlight` (1 read only, 2 control), `hbll`, `hbp` (bit mask of published surfaces), `hbl-off`. The conversion from nits to level (piecewise linear over the 3 points of the marketing table, lower limit 5). Ignoring `brightness-nits` of 0 or below. The calibration dictionary's `current-for-max-backlight`, `current-for-mid-backlight` and `hardware-max-current-limit` (21.4 mA, about 5.99 mA, 21.4 mA. **Not in sheng. Added after confirming from the CoreBrightness disassembly that they are read without a null check**) |
| Source of the analysis | The dyld cache of iOS 17.7.11 21H461 (IPSW, local only, not redistributed), CoreBrightness `__text` near 0x1b62acf00. |
| Not included | sheng's lid, sleep notification and GENI I2C parts. The ambient light sensor. Measured luminance (the nit values stay at sheng's 2/140/500, only slider graduations) |
| License | BSD-2-Clause-Patent (sheng). Not distributed (`license-not-a-concern`). Apple's files are not published |
