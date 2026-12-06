# White widgets (home screen) investigation: WidgetRenderer_Default and chronod (logs of v59 to v61b)

## 1. What the logs establish
- chronod (pid 94) is exec'd right after boot (pid 94, at boot time) and does not exit until the end of the 300 s run. **It never connects to Mali.**
- WidgetRenderer_Default (pid 198 in v61b, pid 195 in v60) is exec'd exactly once, shortly before t=71 s, which is when it first appears in K-z5. There is no exit line, and it **neither crashes nor restarts** (unlike the "8 consecutive crashes" recorded on the Adreno side).
- `mali: connection opened by WidgetRenderer_D` appears once. This is the plugin's logging connection (mlog).
- The plugin log stops at `metal: bundle loaded in WidgetRenderer_Default` (the constructor). SpringBoard, CollectionsPoster and backboardd continue after that with `mem entry`, `metal: plugin in X, accelerator port ...` and `device ready`. **`plugin in ...` (device discovery -> openDevice) never appears for WidgetRenderer.** So WidgetRenderer never creates (never requests) a Metal device. Mali calls: 0.
- There is **not a single** exec of a widget extension process (appex) during the run. The only extensions that appear in exec are PassKitSpotlightIndexExtension (pid 225) and ShortcutsTopHitsExtension (pid 227), both for Spotlight. pkd (pid 161), lsd (pid 95), extensionkitservice (pid 223), runningboardd and containermanagerd are running.
- The launchd log (the only userland log that reaches the console) has one `Missing executable detected. Job: 'com.apple.WebBookmarks.webbookmarksd'` (<Error>). It shows that some jobs have no executable in the rootfs. No widget-related launchd error appears.
- In K-fb (210 s) the widget is a white square. The SpringBoard frame is there, so **what goes inside the frame (the snapshot chronod holds) is not arriving**.
- In v61b at 160 to 181 s, WidgetRenderer calls stay at 0, while SpringBoard makes 253 calls and 71 submits.

## 2. Triage (in order of likelihood)
1. **The widget extension (appex) is not launched, or cannot be launched.** chronod launches extensions through launchd, but there is no exec. Candidate causes:
   - The rootfs lacks the executable or bundle of the extension in question (since there are `Missing executable` cases, the rootfs may be only partially built).
   - The widget extension is not registered in the LaunchServices and PlugInKit databases. pkd is running, but the data area is in its initial state, built from the seed.
   - SpringBoard is not sending requests to chronod (a stage before the first home-screen page is loaded).
2. WidgetRenderer_Default is still waiting for requests from chronod. Metal drawing has not started (an extension timeline is needed before it can start). **So far there is no evidence that this is a GPU (Mali) problem** (0 calls, no crash, no Mali-side errors).
3. Sandbox or entitlement denials. The console is configured not to show `Sandbox:` denial logs, so this possibility remains (it is invisible).

## 3. What cannot be determined (limits of the logs)
- The console (pmsg) shows only kernel printf output and launchd logs. The os_log output of chronod and SpringBoard is not visible.
- On the AdrenoMetal side there is a mechanism (NativeOsLogExport.mm) in which a probe daemon (root, outside the sandbox) writes out the unified log, but it has not been ported to the Mali side. Porting it requires rebuilding the plugin and adding a launchd job.

## 4. v63 diagnostics (small and safe)
- boot-arg `hwdump=255`: at uptime 255 s and 295 s, it prints **all threads of chronod, WidgetRenderer* and SpringBoard** (state, wait event, block hint, user pc/lr/sp), using the same bounded dump as K-freeze.
- What to look for:
  - If chronod's threads are only waiting in mach_msg receive (hint 2), nobody is sending it requests. If they are stuck on ulock (hint 10) or a semaphore (hint 6), it is an internal wait.
  - If SpringBoard's main thread is waiting to send to a port (hint 4), chronod is the one that is stuck.
  - If WidgetRenderer has few threads and all are waiting to receive, the request to host an extension is not arriving.

## 5. Fix proposal (not implemented for now, because the cause is not settled)
- First, on the host Mac, check the contents of the rootfs (root.img) and the data seed:
  - The widget extension bundles (`*.appex`, those containing `WidgetKit`) and whether their executables exist (whether there is a missing-executable case of the same kind as `Missing executable`).
  - `/System/Library/PrivateFrameworks/ChronoCore.framework`, the actual `WidgetRenderer_Default`, and the `chronod` plist (`/System/Library/LaunchDaemons/com.apple.chronod.plist`).
  - Whether the PlugInKit and LaunchServices databases in the data area (`/var/mobile/Library/...`, `/private/var/db/...`) are created on first boot.
- If something is found missing, rebuilding the rootfs (adding the executables) is the smallest fix. If nothing is found, narrow down what is being waited on using the v63 dump.

## 6. Root cause identified and v92 (night of 2026-12-03)
- Cause: the apps that have widgets (29 of them, including Clock, Notes, Weather, Calendar, Maps, News and Reminders) are in `/private/var/staged_system_apps` on the OS volume. On a real iPad, the first-boot data migration (SystemAppMigrator) installs them, but the Data seed is built as "already migrated", and when the seed is built this directory is also left out (make-data-seed.py). Neither the apps nor the extensions existed.
- v92: ported owner-staged-apps from UniXNU-sheng (hakios-staged-apps.patch, boot-arg hsa=1). Before the Data mount, the OS staged_system_apps is union-mounted read-only onto /Applications, and on every boot the LaunchServices DB (*.csstore) in lsd's container is deleted. SIGN-OFF at the 6th reviewer round.
- Result: app icons appeared (they were registered). Widgets are still white. Extension (appex) execs are still 0. One white widget returned, and the page-swipe hitch also returned (233 ms).
- Next: why the extensions do not launch. In uke (iOS 27), there was a case where PlugInKit rejected an extension as "not inside its owning app". Since userland logs (os_log) are not visible, porting log export looks necessary.

## 7. Userland logs (v94, 2026-12-04)
- Method: the Metal plug-in installs os_log_set_hook (a private API) inside WidgetRenderer and SpringBoard and sends its own os_log output to the console through the Mali log (mpl bit 1024, "ol:" lines). The v93 OS_ACTIVITY_DT_MODE (overriding the launchd plist) gave a 0-byte log and was of no use.
- Results:
  - Clock, Weather, Reminders, News, Maps: `extensionNotFound`. The apps were registered, but the widget extension (com.apple.widgetkit-extension) cannot be found in ExtensionKit / PlugInKit.
  - Photos (an app that was in /Applications from the start): the extension is found, but there is no timeline archive. The extension process has never been launched.
- Next: logs from pkd / extensionkitservice / chronod are needed (the plug-in is not loaded into these). The root daemon that reads OSLogStore (NativeOsLogExport.mm of UniXNU AdrenoMetal) needs entitlement-bearing signing (WSL has neither codesign nor ldid; use codesign on the Mac, or install ldid). The uke measures (owner-dataprotect, IconServices, PlugInKit's "not inside its owning app") are also candidates.

## 8. Logs of all processes (v95 to v96l, 2026-12-04)
- Mechanism (final form v96l):
  - hk-oslogd (package/oslogd/hk-oslogd.mm). Signed with ldid, given the logging entitlement, and added to the owner trust.
  - With the kernel's hosl=1, /private/var/ngpu/usrbin is overlaid onto /usr/bin as a union (hakios-usrbin-union.patch, reviewer SIGN-OFF obtained). It contains only two items: hk-oslogd placed under the name IOMFB_FDR_Loader, and a marker file .hk-usrbin.
  - The launchd job iomfb_fdr_loader starts hk-oslogd as root, pid 79, at about 19 seconds.
  - LoggingSupport's os_activity_stream_for_pid(-1) (the LLDB DarwinLog SPI) receives logs of the running system in real time.
  - At 190 seconds the output is collected and written to /private/var/hk-ulog/oslog.log. The kernel prints it to the console during hulog at 251 to 255 seconds. The whole pmsg (pmsg-ramoops-0) is retrieved and read.
- Things learned along the way:
  - launchd does not read replacements of LaunchDaemons (it uses a job cache). This was also the cause of the v93 0-byte log.
  - On iOS 17, the system-wide store cannot be obtained with OSLogStore.
  - Activity stream entries have one extra word in the header, and the message starts at 0x38. proc_imagepath is the 4th word.
  - MGGetBoolAnswer("arm64") = 1.
- Results (v96i / v96l):
  - chronod: after `Extension point com.apple.widgetkit-extension not in the binding map, scanning all extension points`, Weather, Reminders, News, Maps, Calendar, Clock, Photos, Battery and Screen Time all end in `Extension not found` / `Unable to find ... extension directly`.
  - lsd (rebuilds the DB from about 30 seconds): the app extensions are "registered app extension", but all carry `haven't yet registered extension point ...` (every kind: widgetkit, intents, share, usernotifications, and so on).
  - lsd scans the frameworks (33 Frameworks, 163 PrivateFrameworks) and ExtensionKit, and proceeds to `Saved system content database` and `SeedingComplete` (58.4 seconds). However, no line ever appears saying that an extension point was registered.
  - Extension points are defined by NSExtensionSDK in WidgetKit.framework/Info.plist (all 90 frameworks, UIRequiredDeviceCapabilities arm64).
  - The OS has /System/Library/CoreServices/com.apple.launchservices.lsd.csdb (the bundled LS DB).
- Conclusion: the direct cause of the white widgets is that the extension points are not registered in LaunchServices. As a result, extensions (including the OS-built-in Photos) cannot be tied to an extension point.
- Next candidates: investigate why lsd does not take in NSExtensionSDK. Three candidates:
  - the path that uses the bundled csdb
  - the "/System/Cryptexes/App is missing" error
  - the conditions of the framework scan

## 9. Extension points are registered but cannot be found (v96m to v96s, 2026-12-04)
- Static analysis (DSC symbols are read by mounting the OS cryptex dmg 044-76034 at /root/osmnt2 with apfs-fuse. .symbols is LZBITMAP-compressed, so the /root/dsc side cannot be read. Tools are dsx.py / callers.py / xr3 to xr5.py / kx.py in the working directory (not included)):
  - Extension points are registered by `_LSDatabaseClean`. The definitions come from ExtensionFoundation's `+[EXEnumerator extensionPointDefinitionEnumerator]`, which reads `/System/Library/xpc/extensions.plist` (with a .sig signature; all definitions including widgetkit-extension) and the .appexpt files in ExtensionKit/ExtensionPoints.
  - MI's framework scan (Frameworks 33 / PrivateFrameworks 163) covers only those that have PlugIns / Extensions. It is not the registration path for extension points.
  - The bundled lsd.csdb is a list of bundles (it does not include WidgetKit). It is unrelated to extension points.
- Results on the device:
  - v96m: checking the extensions.plist signature from hk-oslogd fails because the AMFI user client cannot be opened (MACF; hk-oslogd is not a platform binary). This does not apply to lsd itself.
  - v96n (added the historical flag 0x8 to the stream, so logs from before 19 seconds are also obtained): in lsd, cdhash is trusted. `Registering extension points` runs, and widgetkit-extension is also registered with platform 2.
  - v96o / v96p / v96s: registration is 192 entries every time, finishing in 24 to 26 seconds (including widgetkit). `Failed to fetch app bundle unit: 0` only indicates that the parent bundle is 0; registration itself succeeds. Clean runs only once, and the DB is not rebuilt (there is no reset after `Seeding database`).
  - Even so, from about 28 seconds on, 105 app extension registrations end up as `haven't yet registered extension point` (widgetkit / share / intents and so on). They are also not found by chronod at 59 seconds.
  - The lookup `_LSExtensionPointFindWithIdentifier` decides by a match of the string ID and the platform. The plugin-side platform is taken by LS from the executable's LC_BUILD_VERSION (`_LSParseLoadCommands` -> LSExecutablePlatformKey; 0 if the key is missing).
  - v96s: reading the appex executables on the device gives platform 2 (the Batteries and Photos widgets). The files can be read normally.
  - An XPC query to LS from hk-oslogd (root) returns error 4099. Opening lsd's csstore gives EPERM. In both cases the DB contents could not be seen from outside.
- Unresolved: why an extension point registered in the same DB with platform 2 cannot be found from a platform 2 appex. Three candidates next:
  - how LS's string table / binding map is built
  - a different DB during Seeding (the DB returned by `_LSServer_CopyLocalDatabase`)
  - lsd's debug-level log (flag 0x20)
- Note: the v96s run started from a chained background command that I believed had stopped. What was written was the same v96s (ALL PASSED), and the run ended by itself and returned to Android. From now on, do not chain with `&`.

## 10. Cause: extensions on the bindfs union at /Applications cannot get a platform (v96t to v96y, 2026-12-04)
- lsdiagnose (/usr/bin, no entitlements): with no arguments it fails to connect to lsd (lookup of `com.apple.lsd.mapdb` fails, 4099). When given a csstore path it can read it. If stdout is not a tty it uses the binary format (`isatty(1)`), so it was run through a pty (v96v). hk-oslogd was given `storage-exempt.heritable` and used to copy the csstore from lsd's container.
- The csstore is saved around 60 seconds after boot (6.99 MB). It is absent on every boot because the v92 kernel change native_ls_store_drop deletes it.
- DB contents (v96w): the ExtensionPoint table has 192 entries, so registration succeeds. ExtensionPointIDBinding is almost empty (1 unit), so lookups depend on a full scan.
  - Connected extensions (the Screen Time and Passbook widgets): `container: /`, `isOnRootVolume: true`, `platform: native`, `extension point ID: com.apple.widgetkit-extension (0x27c)`.
  - Unconnected extensions (Health and others, from staged_system_apps): `container: /Applications/`, `isOnRootVolume: false`, `platform: #` (unknown), only a `raw extension point ID`. The platform distribution is native 675, # 163.
- Mechanism (static analysis): `_LSAddBundlePlugins` reads the platform through `open` -> `F_NOCACHE` -> `_LSParseLoadCommands` only when the length could be obtained with `-[FSNode initWithURL:flags:error:]` and `getLength:error:`. The lookup `_LSExtensionPointFindWithStringID` searches by a match of the string ID and the platform, so it does not find anything when the platform is unknown.
- On the device (v96x/v96y): with the Health widget's executable (bindfs on /Applications from /private/var/staged_system_apps), stat / getattrlist / pread work normally. But FSNode's init fails with -10813 (`-[FSNode getResourceValue:forKey:options:error:]`). Screen Time (apfs on /) succeeds. Comparing NSURL attributes, only on the bindfs side `NSURLVolumeUUIDStringKey` is nil (more than 20 others tried give the same result).
- Conclusion: because the bindfs volume does not return attributes such as the UUID, FSNode fails, the platform of the staged apps' extensions stays empty, and they do not connect to the extension point. Two candidate fixes:
  - (a) Make the kernel's bindfs return the UUID of the underlying volume (ATTR_VOL_UUID and so on). This is a kernel change, so reviewer SIGN-OFF is required.
  - (b) Drop the bindfs union and install the staged apps through the real install path.
  It remains possible that the attribute on which FSNode actually fails is a private key other than the UUID.

## 11. Fix: bindfs capability flags (v97 to v97e, 2026-12-04)
- The change is `patches/xnu/hakios-bindfs-uuid.patch` (`bsd/miscfs/bindfs/bind_vfsops.c`). Every stage has reviewer SIGN-OFF (`notes/display/v97*-reviewer.txt`).
  - v97: return the UUID of the underlying volume (f_uuid / ATTR_VOL_UUID). The UUID can now be obtained, but FSNode still fails.
  - v97b (recorded FSNode's keys with hk-oslogd): the only thing FSNode queries is `_NSURLFileIDKey`, and that was failing on bindfs.
  - v97c: the file ID from getattrlist is correct. The difference from APFS is the capability flags PERSISTENTOBJECTIDS (0x1) and PATH_FROM_ID (0x4000).
  - v97d: kept PERSISTENTOBJECTIDS. Still nil.
  - Static analysis: CoreFoundation's `_MountInfoPrepare` maps PATH_FROM_ID to internal bit 51. `parseAttributeBuffer` fills in the file ID only when this bit is set.
  - v97e: kept PATH_FROM_ID as well (bindfs has no vget, so lookups from an ID end with ENOTSUP).
- Results on the device with v97e:
  - lsd's "no extension point" went from 105 to 0.
  - FSNode for the Health widget succeeds, and `_NSURLFileIDKey` can also be obtained.
  - chronod found the widgets of Weather / Reminders / News / Maps / Calendar / World Clock / Tips. The ones not found are the three PhotosRelive, BatteriesAvocado and ScreenTime.
  - K-fb thumbnail (t=210 s): the top-left widget, which was pure white in v96y, became grey-blue.
- Not yet confirmed: whether the widget content is really drawn (the thumbnail is 96x60). Launch of the widget extension processes.
- The everyday v87 does not yet include this fix.

## 12. Checking the rendering (v97f, 2026-12-04)
- Added a zoomed shot near the widget to the driver (shot s+10. 96x60 at 8 px intervals from (400,150). Reviewer SIGN-OFF obtained). hk-oslogd now keeps only widget-related processes before 50 seconds.
- Zoomed shot (t=210 s): the top-left widget is a grey-blue card with one line of text in the center and a band drawn below it. It is not a white square.
- Widget extensions that launched: GeneralMapsWidget, TipsWidget, FindMyWidgetItems, FitnessWidget.
  - GeneralMapsWidget emits `timeline requested (of size systemMedium)`. The lookup of `com.apple.locationd.registration` fails with `No such process` (locationd is not running). The top-left widget is presumably Maps showing without a location.
- Conclusion: the white widget is fixed (the widget extension launches and renders). The poor content is because services such as locationd are absent, which is a separate problem.
- The log still hits its cap at 61 seconds (chronod is at 296 lines).

## 13. Everyday version v98 (2026-12-04)
- `loader-payload-boot_a-full-v98.bin` (sha 908a559c..., candidate check 269 is ALL PASSED).
- Contents: the kernel is v97f (231-kernel-v97f: the bindfs fix and the K-fb zoomed shot). The boot args are the v87 everyday ones (m8g) plus `hch=1 hsa=1` (the args are 997 B, close to the 1000 B limit). There is no hosl, so hk-oslogd does not run. The addon is the v97f one.
- On the device (once): it ended by itself and returned to Android. K-apps shows "staged union stage 5 status 0, LaunchServices drop 1001". The zoomed shot is the same as v97f, and the widget is rendered.
- The tablet's boot_a now holds v98 (replacing v87).
- Caveats:
  - The previous `/private/var/hk-ulog/oslog.log` remains in Data, and the kernel prints about 840 lines of it to the console at 251 seconds (it is not erased because hk-oslogd does not run). It is harmless but old content.
  - Now that widgets work, the page-swipe hitch may return (see widgets-cause-hitch).

## 14. Page-swipe speed (per-second aggregation of K-flip, t=161 to 179 s, 2026-12-04)
- v91 run3 (widgets removed, no staged union): 57.4 fps.
- v92 to v97d (with staged union; the widgets are broken and not drawn): 51.0 to 51.5 fps. The median of the per-second maximum gap is about 25 ms.
  - Only the 33 fps of v96y is an outlier.
- v97e / v97f / v98 (widgets work): 44.5 to 44.9 fps. The median of the maximum gap is 50 to 61 ms.
  - Seconds with a swipe: 49.0 fps in v97d -> 44.0 fps in v98.
  - Idle seconds: 53.4 -> 46.0 fps.
- Conclusion: because the widgets now work, page swipes became about 6 fps slower (51 -> 45 fps). The rendering is the widget extensions and WidgetRenderer.

## 15. Widget rendering cost (v97d vs v98, the plugin's `pl:` lines, around 161 seconds, 2026-12-04)
- Passes per command buffer (about 1 frame): 5.5 -> 10.2.
- What increased is small offscreen passes. Per cb: 80x58 at 1.28, 106x106 at 0.66, 256x64 at 0.64, 66x11 at 0.64, 299x80 at 0.64. The widget content (rounded-corner masks, shadows, text and so on) appears to be redrawn every frame.
- Draws in screen-size passes: 26 -> 53.
- GPU time of full-screen passes (`pl: gt`, 80 passes): mean 1.88 ms -> 1.56 ms, so it did not increase.
- backboardd's submits to the GPU: about 30 -> about 47 per frame (K-z5, 152 to 182 s).
- cb rate: 52/s -> 43/s.
- Reading: it is not the amount of GPU computation; the fixed cost per pass and per submit (metal2vulkan, PanVK, CSF submit) lengthens the frame time.
- Next candidates:
  - Measure and reduce the fixed cost of small passes (merge submits, make small RT passes lighter).
  - Record a breakdown of backboardd's per-frame CPU time (the hht timeline).

## 16. Consulting the reviewer (2026-12-04, `notes/display/v99-pass-cost-consult.md` -> `v99-pass-cost-reviewer.txt`)
- What the existing logs show (v98, difference from 152 to 182 s):
  - The kernel's `groupSubmit` is 0.0023 ms/submit, and `hkRefreshCopies` is 0.48 ms/call (464 ms over 959 calls).
  - The whole externalMethod of selector 8 (MALI_GROUP_SUBMIT) went from about 1.38 to 1.96 ms per presented frame.
  - The fps difference (51.1 -> 44.9) is about 2.68 ms per presented frame. Kernel lock waits are not the main cause.
- Confirmed path: metal2vulkan batches multiple passes into one vkQueueSubmit. However, the Darwin shim (`drm_darwin.c` 990-1027) breaks up PanVK's stream array and makes an IOKit round trip for every non-empty stream. This increases the submit count.
- The GPU side cannot be ruled out either. The per-CB total can grow (cb547 in v97d is 3.9 ms, cb554 in v98 is 4.9 ms).
- Fixed costs found in the source:
  - The shim's `process_waits`: waits for syncobj on the CPU, and after 2000 iterations does usleep(100).
  - Kernel: gpuFaultScan is done on every submit while holding gLock.
  - Pass log: synchronous I/O (mlog does IOConnectCall while holding a mutex).
  - presenter: does waitUntilCompleted for every presented frame.
- Reduction proposals in priority order:
  1. Pass consecutive non-empty streams in a single IOKit call.
  2. Fold raw CBs that contain only a barrier into the neighbouring encoder.
  3. Framebuffer cache.
  4. Make the tiler / FB descriptors of small passes lighter.
  5. Kernel waits.
- Top-priority next step: one run that links, for the same CB, "pass replay time", "time waiting for the fence on Darwin" and "number and time of streams handed to IOKit". Measurements are aggregated in memory and only one line is printed per second.

## 17. Measurement version v99 (plugin timeline, 2026-12-04)
- Contents: v98's boot args plus `mali-timeline=1`, with `mlogoff` set to 23. hch / hbx / hfb were dropped to fit the args into 1000 B (995 B). No code changes.
- pmsg (512 KiB) wrapped around. The first half of the page swipes (150 to 180 s) and K-flip were lost; what remained is from 179 s onward and the 270 s swipe (84 draw CBs).
- Draw CBs (backboardd, median per pass count):
  - 13 passes (50 CBs): replay wait 9.6 ms, submit 2.8 ms (CPU total 12.3 ms), GPU 8.4 ms, commit->completion 19.1 ms.
  - 16 to 18 passes (27 CBs): CPU 13.4 to 14.6 ms, GPU 12.6 to 15.7 ms.
  - 20 passes (2 CBs): CPU 16.9 ms, GPU 10.6 ms.
- Regression: CPU (replay plus submit) grows by about 0.50 ms per pass and about 0.13 ms per draw.
- Conclusion: when widgets increase the passes, the encode thread's CPU (the part where metal2vulkan replays encoder calls and records them into Vulkan) exceeds the 16.7 ms budget of 60 fps. The GPU is also close, at 13 to 15 ms. The kernel submit (about 0.002 ms/call) is not the main cause.
- After the measurement, boot_a was returned to v98 (write-v98.sh, read-back MATCH).
- Next candidate: investigate what makes up the fixed cost per pass and per draw in replay (metal2vulkan's recording), and reduce it. Among the reviewer's proposals, items 2 to 4 (folding barrier-only CBs, framebuffer cache, making small-pass preparation lighter) act on this part.

## 18. Consulting the reviewer (2nd time, `notes/display/v100-replay-cost-consult.md` -> `v100-replay-cost-reviewer.txt`)
- Re-reading the regression: with only the 69 samples of the 270 s swipe, it is 0.42 ms/pass and 0.22 ms/draw. The correlation between pass count and draw count is 0.94, so the two slopes cannot be added. The two 20-pass samples are from around 179 s.
- `rep + sub` is the elapsed time "from commit until submit returns" and includes the time for CBs queued earlier. It is not necessarily the CPU time the worker actually used (in two samples with the same 17 passes, the difference in rep moved into age).
- Suspects in order (from source inspection; weight not measured):
  1. Descriptor set 0 per draw. Even when the contents are the same, it allocates -> writes -> hands the update to PanVK every time (`render.rs` 6748-6778, `binding.rs`).
  2. The per-draw scan and comparison of the argument tables (`refresh_bind_state` / `refresh_reading`, Mutex).
  3. Per-pass primary/secondary boundaries, PanVK's tiler / FB descriptors, tiling flush.
  4. Pipeline lookup and PanVK's draw preparation.
  5. render pass / FB / view. There is a cache, but the FB is created every time.
- Reduction proposals and expectations (estimates, per draw CB of one frame):
  1. Inside an encoder, reuse the same set 0 as the previous one. With a 50 % hit rate and 20 us each, about 1.0 ms.
  2. Skip the scan of argument tables of stages that have not changed. About 1.0 ms.
  3. Make the primary/secondary boundary of small passes lighter. 0.25 to 1.0 ms. Large effort and risk.
  4. FB cache. About 0.1 ms, low priority.
  - Hand the first batch to the worker earlier. What can be overlapped before commit is only about 0.5 ms at the median.
  - Multiple workers (per CB) are medium to large effort. Running the passes within the same CB in parallel is a large design change.
- Next single measurement (without changing the rendering):
  - Break the worker's actual work down per CB (its own CB / waiting for a preceding CB / time it could not run).
  - Only on sampled CBs (1/8), measure four draw intervals (settle, bind, set0+write, record). Also count how many times set 0 matched the previous one exactly.
  - Encoder start and end times, and the breakdown of submit.
  - Output is one line per second from backboardd (about 6 KB in 30 seconds). `work_counts.rs` alone is not enough.

## 19. Prior art (2026-12-04)
- **UniXNU/AdrenoMetal (Snapdragon, same frontend and metal2vulkan)**: our build uses the patch series as of d6ca655.
  - The Droid-VM draw-path speedup patches 0024 to 0037 (keeping push and table bytes, keeping the bind vector, looking up the final pass by reference, batching barriers on the stack, a hash table on the draw path, and so on) are already in d6ca655 and included in the current build.
  - The 164 commits after d6ca655:
    - 241f355: give the recording thread the same policy and priority as CoreAnimation's render thread. The reason: its priority had dropped from 47 to 37 and it was waiting to run.
    - 6412246 / 9bf8690: the lowering thread. No fps improvement on sheng, and one boot hung at the logo, so it is disabled by default. Not adopted.
    - c2847ce: ported the patch series to upstream metal2vulkan 963f0e64 (25 patches).
- **Upstream metal2vulkan (steelbrain)**: after 720ef1ce (10/14) there are changes that directly reduce the CPU load seen here.
  - ed3ca3aa1: pass set 0 by push, share the pipeline layout.
  - 0a7b64f41: if what is read has not changed, re-bind the previous set 0.
  - 31421e12b: bind the set 0 buffer with a dynamic offset.
  - 057a44d02: do not take the shared lock for draws whose shape does not change.
  - b2df1add0: reuse set 0 for draws where only the offset moves.
  - All are included in 963f0e64 (11/05). PanVK has `KHR_push_descriptor = true`.
- **MaliMetal upstream (RK3588, "Frame rate (2)" in docs/notes.zh-CN.md)**: there was a problem where replay fell onto an A55 (a slow core) and took 14 ms, fixed with both `mali-epri=50` and `sched-slowcpus=0xf0` (either one alone made it worse).
  - On TB375FC in v99, all 69 replay samples run on A715 (cores 4 to 7), so this problem does not occur.
- Trial application onto 963f0e64 (working directory /root/stage2/m2v-963-try):
  - AdrenoMetal's 25 patches: all applied.
  - Not applied: MaliMetal's 0100 / 0101 (YCbCr), our v57 (mq), v75 (MetalColorWrites), v76, v78 (pass timestamps).
  - Applied as is: v79, v81.

## 20. Port to metal2vulkan 963f0e64 (v100, 2026-12-04, not yet on the device)
- Build procedure: added an `M2V963=1` branch to `scripts/build-metal-plugin.sh` (committed).
  - Apply AdrenoMetal 6d7f734's 25-patch series on 963f0e64, and bring in MaliMetal's 8 MiB block.
  - Then apply `v100-m2v-port.py` (port of v57 / v75 / v78), v79, v81, and `v100-m2v-post.py` (deviations became a Set, and handling of three names that disappeared).
  - The bridge is `v100-bridge-port.py`: metal_level is gone, `host_page_textures = InPlaceWrites`, `pipeline_waits = Exact` (same as AdrenoMetal), texture counters, SharedEventListener.
  - MaliMetal's YCbCr 0100 / 0101 are not ported (upstream, the processing that imitates Metal's filter has itself been removed).
- Result: the plugin, gpu-test, trust (v100), addon and payload built.
- Size problem:
  - The payload file is 61.7 MiB, exceeding 95 % of the FAT 64 MiB. Added `[payload] fill_ratio = 0.98` (made settable in UniXNU's payload.py; 64 MiB is the whole LK Boot Ramdisk reservation, so size_mib cannot be raised).
  - The pre-write check is FAIL v3: the decompressed kernel region is 54,553,152 B, which exceeds the device-confirmed limit of 54,231,360 B by 322 KB. The cause is that the addon (already compressed internally) grew from 9.94 to 11.07 MB. v100 was not written.
- Candidate for trimming: PanVK (libvulkan_panfrost, 18.8 MB, 2.15 MB after LZMA) includes all of arch 6 / 7 / 10 / 11 / 12 / 13 / 14. G615 is arch 11 (pan_model.c). Keeping only arch 11 should shrink it a lot (change Mesa's meson arch list and the dispatch in panvk_arch_dispatch, then rebuild).
  - Removing the diagnostic patches (v79, AdrenoMetal's recording facilities) saves only a few tens of KB.

## 21. v100b device results and the reviewer's analysis (2026-12-05)
- v100b (the 963f0e64 plugin with an arch-11-only PanVK): the decompressed kernel region is 53,358,336 B, within the limit (ALL PASSED). On the device it ended by itself and returned to Android. But page swipes ran at **24.6 fps** (v98 was 44.9 fps).
- Comparison of v100t (v100b plus the timeline) with v99 (draw CBs, 13 passes, about 95 draws):
  - Page swipe (around 179 s): GPU 8.6 -> **34.2 ms**, commit->GPU start 11.2 -> 31.5 ms, submit 3.0 -> 0.4 ms.
  - 270 s swipe: GPU 8.4 -> 6.2 ms, submit 2.8 -> 0.1 ms.
- The reviewer's analysis (`notes/display/v101-v100-regression-consult.md` -> `v101-v100-regression-reviewer.txt`):
  - Most likely cause: draws that read a YCbCr texture (the wallpaper, format 500) moved from the old version's "read the converted image with a GPU sampler" to the new version's "read the original 2 planes as texel buffers and compute the color conversion and a 4-tap linear filter per fragment" (`lower/sampler/in_place.rs`). The decision in v100 to drop 0101 as "no longer applicable" was wrong.
    - The new version has three YCbCr paths: in-place reads of the texel buffer, the Vulkan YCbCr sampler, and the converted image.
    - The plugin still sets `M2V_YCBCR_FILTER` / `M2V_YCBCR_MEMO`, but the new version has no reader for them.
  - v75 (MetalColorWrites), v78 (NO_SRGB_TWIN), v57 and M2V_CLAIM are in paths that still take effect in the new version.
  - Why `pl: gt` does not appear: in the new version, the first inline instance (`inline_first.rs` 501) and the inline split (`inline_splits.rs` 580) start the render pass directly without going through `PassSteps::begin`. The v78 hook is missed on those paths (that the hook is missed is settled; whether all the target passes were inline is unconfirmed).
  - `v100-bridge-port.py`: the texture counters are in the new order, but the plugin's display names are still the old ones (the meanings of `cp` / `bk` differ).
  - How to fix:
    1. Confirm: an A/B with `mali-skip-format=500` on the v100 line.
    2. Equivalent of 0101: when `M2V_YCBCR_FILTER=device`, route only the targets that would become a linear texel-buffer sample to the converted image and the device filter (the small way is to not produce software in-place via `TextureFacts`).
    3. Equivalent of 0100: only if the refresh of the image path is expensive.
  - Adoption: everyday use stays on the 720ef1ce line (v98). Isolate on the 963f0e64 line, and adopt it if page swipes return to the old level. If they do not, take the old version as the base and bring in the set 0 improvements individually.
- boot_a was returned to v98 (write-v98.sh, read-back MATCH).

## 22. Wallpaper A/B (v100s, 2026-12-05)
- v100s: v100b plus `mali-skip-format=500`, with the draws that read the YCbCr wallpaper removed. To fit the args into 1000 B, hch / hbx / hfb were dropped and mlogoff=7 was used (999 B).
  - v98s (the old version under the same conditions) could not be built. The reason is that the v98 payload script is checked against the current plugin build output, and the old version's output has been overwritten.
- Page swipes (K-flip, 161 to 179 s): v98 (old version, with wallpaper) 44.9 fps, v100b (new version, with wallpaper) 24.6 fps, **v100s (new version, no wallpaper) 43.1 fps**.
- Conclusion:
  - It is settled that the new version's degradation is caused by the wallpaper's YCbCr handling (in-place reads of the texel buffer).
  - Even the new version without the wallpaper does not reach the old version (with wallpaper). Even with an equivalent of the 0101 fix, the new version is unlikely to beat the old one. AdrenoMetal also records that the new paths (lowering / commit / warm) gave no fps improvement.
- boot_a was returned to v98 (MATCH). Everyday use stays on v98. The `M2V963=1` and `MESA_IOS_OUT` build branches are disabled by default (the build is done as before).

## 23. Wallpaper fix for the new version (v100c, 2026-12-05)
- `scripts/v100c-ycbcr.py`: when `M2V_YCBCR_FILTER=device` (boot arg mali-ycbcr-filter=device), `planes_in_place()` (texture/ycbcr_image.rs) returns `KeptImage::Device`. A YCbCr texture holds only the converted image and is sampled with the device filter (the same effect as MaliMetal 0101). It was built into the M2V963 branch of build-metal-plugin.sh.
- v100c (v100b plus this fix, args the same as v98): ALL PASSED (53,352,576 B decompressed). On the device it ended by itself and returned to Android. The wallpaper was drawn correctly (K-fb thumbnail).
- Page swipes: v98 44.9 / v100b 24.6 / v100s (no wallpaper) 43.1 / **v100c 41.9 fps**. The median of the maximum gap during swipes is 50 ms for v98 and 62 ms for v100c.
- Conclusion: the wallpaper fix recovered most of it, but the new version is about 3 fps slower than the old one. The shorter submit (about 3 ms -> 0.1 to 0.4 ms) has no effect on frame time. The remaining difference lies in other processing of the new version (GPU side or replay). Everyday use stays on v98.

## 24. Static audit of the rendering path (two independent reviewers independently, 2026-12-05)
- Brief: `notes/display/v102-render-audit-brief.md`. The reviewer's answer: `v102-render-audit-reviewer.txt`. The reviewer's answers are summarized below.
- **Points on which both agree**
  - New version's wallpaper: for every encoder that uses YCbCr, it records a refresh every frame. This is a full-surface compute comparison, update_buffer, and `Barrier::everything()` four times (new `ycbcr.rs` 878-957). The old version skips the recording itself with `M2V_YCBCR_MEMO` (a sample hash). The plugin still sets `M2V_YCBCR_MEMO=4096`, but the new version has no reader. From the difference between v100s and v100c, the upper bound is about 0.7 ms/frame (reviewer).
  - The reason submit went from 2.8 to 0.1 ms in the new version is that the work moved to the scheduler thread. In the old version, the thread that committed submits by itself (old `scheduler/mod.rs` 239-275, new 857-889). "replay +2.4 ms" is an apparent value that includes the shift in where the waiting happens. The new version's GPU start time is measured after the barrier (reviewer).
  - Old version's set 0 per draw: even when the contents are the same, it allocates and writes every time (old `render.rs` 6748-6778). The proposal to reuse it when it matches the previous one gives 0.5 to 1 ms/CB (reviewer's top item, also confirmed by reviewer).
- **Points raised only by one reviewer (large)**
  - **The whole runtime is built with `opt-level = "z"` (size first)** (`build-metal-plugin.sh` 172-174, for size reasons). MaliMetal originally used only fat LTO, and `build-bridge.sh` lines 25-26 say "most of the display thread is small functions of the runtime, so cross-crate inlining is needed". The 10 to 12 ms of replay is mostly this Rust code. The expectation is -2 to -4 ms (a guess). The size freed by making PanVK arch-11 only (about 0.9 MB) may be redirected here.
  - **`refuse_rebinds` is not set in either the old or the new bridge.** Every encoder call is cloned into the re-encoding log (RenderLog). AdrenoMetal calls `device.refuse_rebinds()`. The bridge makes no rebind calls, so turning it off is safe. -0.2 to -0.6 ms (a guess).
- **Points raised only by the other reviewer**
  - The frontend's `setBytes` copies data twice, into a vector and a closure (common to old and new, small).
  - Reuse the result of immutable small widget passes (large, but difficult).
  - The GOP display copy (2 to 3 ms of GPU).
- **Efficient verification (fewer device runs)**
  - Size can be judged on the host alone: change the profile (for example opt-level 3 for the runtime only), build, and compare the decompressed size to the limit.
  - CPU cost can be compared on the host: the new version has `examples/host_ab` (ns per draw / pass / commit; WSL has lavapipe; the metallib is built once on the Mac). There is also `command-replay` in `metal2vulkan-validation`.
  - On the device, do the A/B in one boot: environment variables are OnceLock, so switch them by uptime window. However, opt-level and refuse_rebinds cannot be switched.
  - In runs that measure fps, drop bits 1 / 8 / 64 of mpl (pass log) (mpl=546). The synchronous log at 161 to 166 s overlaps the fps window.
- **Proposed plan**: take the old version (v98) as the base, build a version with the following three, confirm its size on the host, and judge it with one device run.
  - runtime opt-level 3
  - refuse_rebinds
  - arch-11 PanVK (to free space)
  
  Then add the reuse of set 0. For the new version, re-judge with the same three plus memo (equivalent of 0100).

## 25. v103b: old version with bridge opt-level 2, refuse_rebinds, and arch-11 PanVK (2026-12-05)
- Build switches (`build-metal-plugin.sh`, the default is as before): `PROFILE_OPT` (the bridge's opt-level; the default is "z"), `V103_REFUSE=1` (`scripts/v103-bridge.py`; sets `options.refuse_rebinds = true` in the old version's bridge), `MESA_IOS_OUT=build/mesa-ios-a11`.
- Size:
  - With opt-level 3 (v103) the addon is 10.83 MB and 54,304,208 B decompressed. It exceeded the limit by 73 KB, so it was not written.
  - **With opt-level 2 (v103b)** the addon is 10.63 MB and 54,138,240 B decompressed (about 93 KB left). ALL PASSED.
- On the device (args the same as v98): it ended by itself and returned to Android. Rendering is correct (the zoomed shot is the same as v98 for both the widget and the wallpaper).
- Page swipes: v98 44.9 -> **v103b 48.2 fps** (166 to 179 s: 44.7 -> 48.3; seconds with a swipe: 44.0 -> 46.7). The median of the maximum gap during swipes is 50 ms in both.
- Conclusion: the reviewer's point (the size-first opt-level z slows replay) was right. The contributions of opt-level and refuse_rebinds were not separated (refuse_rebinds cannot be switched during a boot).
- Remaining: only about 93 KB of headroom in size. Next candidates are reusing set 0 (old version; the reviewer's top item) and removing the double copy in `setBytes`.
- 2026-12-05: **v103b became the everyday version.** It was written to boot_a (write-v103b.sh, sha 8050c1f6..., read-back MATCH), replacing v98.

## 26. v117a: revisiting home-screen fps and "early scheduled" (night of 2026-12-05)
- Hypothesis: the render server issues the swap after each frame's CB becomes scheduled (after replay plus submit), and advances to the next frame after the swap retires. In the heavy frames of v99, sch is 12 to 16 ms, and in frames exceeding 16.7 ms it misses the next vsync (intervals of 16.7 / 33.3 ms).
- Implementation: boot-arg `mesch` (`scripts/v117-plugin-patches.py`; =1 runs the render server's draw-CB scheduled handler at commit time, =2 toggles ON/OFF every 4 seconds of uptime). The order is preserved by one encode thread per process and one Vulkan queue with mq=1. Owner trust v117, commit "v117: mesch ...".
- On the device, v117a (v114p's kernel with BT, args for fps measurement plus `mali-timeline=1 mlogoff=23 mesch=2`): it ended by itself and returned to Android. While ON, offer->done stretched from 6.6 to 12 ms, confirming that offer moved earlier.
- **Important finding: page swipes are already at 60 fps while animating.** Of the 698 draw CBs from 160 to 180 s, there were only 2 misses of the 33 ms class (both with ON and with OFF). K-flip's "46 to 49 per second" is an apparent value that counts the 200 to 280 ms rest periods after each per-second swipe, when there is nothing to draw. The earlier "48 fps" was also counted this way.
- What does not reach 60 fps is the upward swipe from the bottom edge of the screen at 270 s (11 passes, about 7 screens' worth): regular misses of "16.7, 16.7, 16.7, 33" give about 47 fps. sch is 5.6 ms and the render GPU is 10 ms, so the render server side is not the limit. Both v99 (without mesch) and v117a (ON) have 16 misses in 1.4 seconds, so mesch has no effect. The limit seems to be the client (SpringBoard's gesture handling) CPU, or the total GPU including other processes (unconfirmed).
- Conclusion: mesch stays disabled by default (the code is in, but it does nothing without the arg). boot_a was returned to v115 (MATCH).
- Next candidate: capture SpringBoard / backboardd thread times during the bottom-edge swipe, and the GPU usage of all processes, on the same time axis.

## 27. Correction: the bottom-edge swipe is also 60 fps (night of 2026-12-05)
- The statement in section 26 that "the bottom-edge swipe is about 47 fps" is wrong. When a `tl` line is long, the records at its end are cut off (it ends midway, like `25.12.3`). Heavy frames have long numbers, so the last CB of a line is dropped. Counting only draw CBs, or only copy CBs, shows a regular "33 ms", but that is missing records.
- Counting draw and copy together as one frame (``tools/pipeline/slots.py`), 270.0 to 271.6 s is 85 frames, with a mean of 16.5 ms. The 2-vsync gaps are only the 5 right after the gesture starts (24.8 to 42.2 ms).
- Conclusion: in the synthetic swipes, both page swipes and bottom-edge swipes run at 60 fps while animating. What remains is only a hitch of about 150 ms right after the gesture starts.
- Measurement note: in `tl` parsing, discard truncated records and use both draw and copy. K-flip's "frames per second" includes rest time, so do not use it as fps.

## 28. Gesture-start hitch: v118a/b warm-up, v119b journal off (2026-12-05)

- Hitches (CA age >= 10 ms) appear only at the first use of an animation after boot (~56-68 s, and the first bottom-edge swipe at
  270 s); later page swipes have none. So it is a first-use cost (pipelines / cache entries / BOs made for the first time).
- v118a (mwarm=1, utility QoS): no `warm:` line (throttled I/O, never finished in the run); its 270 s frames 56/91 ms were a cache miss
  run (mkdir/rename/write + Mesa compile in the samples), not the warm-up.
- v118b (default QoS, start/progress lines): warm-up ran, 2310 files / 45 MiB in 1028 ms; read leaves 20 -> 5, but first frames
  21/21/15 ms vs v117b 22/29/7 ms: no real change. Taken out again (v119b-nowarm.py).
- Found: the render pipeline journal (pipelines.log; fopen/fwrite/fclose + quartzCoreCallers() backtrace/dladdr/vm_read) ran on the
  render thread for every pipeline and specialization, always on. v119 (scripts/v119-journal.py): only with mjournal=1.
- v119b: fclose/fopen gone from the samples, but 270 s frames 45/14 ms (sum ~ the same, 171 samples vs 187/175). Remaining in the
  first frames: shader cache read/open ~8 ms, IOKit/drmIoctl (BO allocation) ~7.5 ms, pipeline creation ~8 ms, the rest QuartzCore CPU.
- Note: the sampler's NativeMaliMetal symbol names are nearest exports (NBWaitInFlight returns at once; hakios_watch_on is a getter),
  so only libc/libsystem/IOKit leaves are trustworthy.
- Next candidate fix: pre-create QuartzCore's pipelines at render-server start (replay of a journal recorded once with mjournal=1).
- boot_a = v114p after every run (MATCH).

## 29. Pipeline pre-creation (v119c-v121c, 2026-12-05/06)

- v119c (K-pipe records): the first bottom-edge swipe made 6 QuartzCore render pipelines in its first 60 ms on the render thread
  (3-5 ms each with every cache hit; 35 ms in 270-271 s). That is ~25 of the ~57 ms of hitch frames.
- web research (web research, Downloads/deep-research-report.md): no prior project pre-creates pipelines; they only persist caches (which we
  already hit). So own code: scripts/v120-prewarm.py.
- v120: the render server records each pipeline's key (library path, function name, specialization flags + constants, label, 8 colour
  attachments, depth/stencil, samples, topology, rasterization, vertex layout = what renderDescriptor reads) in <cache>/hk-prewarm.txt;
  6 s after the device opens a utility thread makes them again into a memo; requests with a memo key get the memo's state.
  Replay self-check: the rebuilt descriptor's key must equal the line (0 mismatches in every run).
- v120b/c/d (same image, 3 boots): 26 -> 77 -> 78 replayed, 0 failed. v120d: pipeline creation in the swipe window 0.5 ms (v119c 35 ms);
  frames 35/4/4/4 ms (v119c 22/21/14); sampler 102 samples vs 162. Remaining first frame: GPU 27 ms + BO allocation (IOKit) ~6 ms.
- Size: the pre-creation code pushed the kernel field over (v120a +7.9 KB, v121a +14.7 KB); v120b-minsize.py and v121b-trim.py
  (empty bodies of mjournal/msamp-only diagnostics) bring v121b to 10 KB under.
- v121 (v121-pre-default.py): on by default, mpre=0 turns it off (the everyday args are 998 B).
- v121b (everyday args = v114p) ran 300 s and returned to Android; v121c (same plug-in, mlogoff=23 + timeline): 270 s frames 21/8.
  The K-pre replay line is often missing from pmsg even when it ran (v120c/d stats said replayed 77/78).
