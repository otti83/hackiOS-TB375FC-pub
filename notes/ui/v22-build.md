# v22 build record: stabilizing the lock screen (2026-12-01)

The real-device result of v21 is in [../../logs/stage2b-v21-run2-photo/RESULT.md](../../logs/stage2b-v21-run2-photo/RESULT.md). The lock screen appeared for the first time in v21, but the wallpaper flickered, the battery was red (0 %), and the aspect ratio of the Apple logo at boot was distorted.

In v22 only the payload and kernel changed. FD is the same as v21 (`ebc1608f…`, reviewed). It has not yet been tried on the real device.

## 1. Wallpaper flicker
- **Meaning of the exit reason**
  - Namespace 7 of `reason=7/0x3` is `OS_REASON_LIBXPC` (xnu `bsd/sys/reason.h:94`). libxpc (the launchd side) terminated the process, and it ended with signal 9.
  - What was terminated is the wallpaper's poster extension. In run 2, CollectionsPoster 24 times and KaleidoscopePoster 3 times. In run 1, CollectionsPoster, AegirPoster, and UnityPosterExtension.
  - Each time an extension draws, it is killed and PosterBoard restarts it, so the wallpaper turns on and off.
- **Existing examples**
  - In UniXNU-sirius ac0c900, the same phenomenon is written in the known issues of `AGENTS.md` and is not fixed. `docs/evidence/sirius-spawn-20261028-ephemeral.log:667` has the exact same `CollectionsPoster status=9 ns=7 code=3`.
  - In the main UniXNU's alioth (bangbang0822, `docs/devices/alioth-bangbang0822.md:392`), `sheng-lite` stops AegirPoster and KaleidoscopePoster by launchd label. In boots where they are stopped, those two never appear.
  - sheng and alioth-taishang, which have a GPU, draw with Metal, which cannot be used on this device without a GPU.
- **v22 fix**: as in alioth, stop them by launchd label. The mechanism uses `sheng-disable-jobs` from sirius's `BootWatchdogPolicy.c`, written to `disabled.plist`. The labels to stop are the following 4, taken from the `Info.plist` of each appex on the OS volume:
  - `com.apple.WallpaperKit.CollectionsPoster`
  - `com.apple.WatchFacesWallpaperSupport.KaleidoscopePoster`
  - `com.apple.NanoUniverse.AegirProxyApp.AegirPoster`
  - `com.apple.UnityPoster.UnityPosterExtension`
- **Expectation**: the wallpaper will no longer appear (black) and the flicker should stop.
- **Menu**
  - Item `p` behaves the same as v21, without stopping the posters. Use it for comparison.
  - The default is `o` (stop the posters).
- **Not confirmed**: whether disabling by launchd label works on the extensions' XPC services. It is recorded as having worked on alioth, but this must be confirmed on the real device for this tablet.

## 2. Battery
- Created `package/Tb375fcBattery.cpp`. It is an IOPMPowerSource with constant values: by default 100 %, external power present, not charging.
- Based on UniXNU-sheng 9a69dc2.
  - From `ShengBattery.cpp`, the class shape and all the properties set by `publish()` were used with the same calls.
  - From `BatteryProbe.cpp`, the class's late registration method was used.
  - The DSP battery manager, charger, and keyboard parts were removed.
- Values can be changed with boot arguments: `hakios-battery=0` (do not use), `hakios-battery-percent=N`, `hakios-battery-ac=0`.
- A driver for the real fuel gauge (MT6897's fuel gauge) will be made later.

## 3. Aspect ratio
Not fixed. The reasons are as follows.
- What is distorted is iOS's own Apple logo screen (backboardd's boot screen). It is not the kernel's or the loader's logo.
- This device's panel is landscape in its native orientation (2944x1840). The J120 iPad is portrait natively (2048x2732), so it is thought that the portrait image is being stretched to landscape without rotation.
- On UniXNU's tb365fc, the panel is portrait natively (1600x2560), and the logo and UniXNU's menu appear in the correct shape.
- To fix it, the display orientation (rotation) must be communicated to iOS. This would change how GopFramebuffer handles geometry, so it is not cheap. The lock screen itself appears correctly, so this is postponed.

## Deliverables
- Image: `stage2b-out/loader-payload-boot_a-full-v22.bin` (`9f65f4ce65ab137e0b5ab79428a00cc7dbbf0ed77ec938a36dcc42ecb85f332b`)
- Payload: `a6aef69f…`
- Kernel: `d92f8d9d…`
- FD and loader are the same as v21 (`ebc1608f…`, `a9f7e4cd…`).
- Boot argument lengths: o is 945 characters, p is 737 characters, i2 is 964 characters. These are quite close to the limit of 1000, so care is needed the next time arguments are added.

Test results:
- Host tests: all 79 items passed (`stage2-out/payload-v22/tests-v22.log`).
- verify_candidate: ALL PASSED.
- QEMU s0: PSCI reset at t=67 s. QEMU does not reach the late display probe, so the battery line cannot be confirmed here.

## 4. Other
- The diagnostics (`mem:`, exec, exit, EL0) remain as in v21.
- STOP is 600 s.
