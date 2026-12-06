# App switcher thumbnails are white (2026-12-06, v122b..v122d hk-oslogd probes)

- Snapshot files (v122d listing at ~285 s, 55 files):
  - `sceneID:<bundle>-default` files (the real UI snapshots of an app scene) are **0 bytes**: mobilesafari, mobilecal, mobileslideshow;
    written ~65-80 s into the boot (MobileSlideShow logs "Performing snapshot request (type 1)" -> "complete" at 71 s), old ones too.
  - `{DEFAULT GROUP}` files (launch images from splashboardd) have content but are one flat colour at 64x40:
    AppStore/slideshow 255,255,255; Preferences 242,242,247 (systemGroupedBackground); Safari ~254 (a few darker pixels).
  - So the switcher shows the launch image (white) because the scene snapshot is empty.
- Not yet known: which call produces the empty file (scene snapshot = render server render of the app's context into an IOSurface, then
  ImageIO encode). Suspect: the IOSurface the render server renders into is not CPU-readable / not written back by metal2vulkan, so the
  encode yields nothing. v122d's row budget was used up by ~115 s (MobileSafari TabSnapshotCacheEntry 97 rows, backboardd XPC 60), so no
  rows from the user's later switcher use.
- Next probe: drop those noise rows; log SpringBoard/XBApplicationSnapshot/ImageIO errors after 120 s; check an IOSurface from
  CARenderServerRenderDisplay for CPU contents in hk-oslogd.

## web research (2026-12-06, Downloads/deep-research-report２.md)
- Mostly generic; no source for the iOS 17 snapshot path beyond class names (XBApplicationSnapshot etc.). Claims KTX on iOS 10+ (forensics).
- Its main theory (GPU result not synchronised to the CPU side of the IOSurface) is weak here: our textures over IOSurfaces are linear
  over the surface's own memory with cache maintenance (NativeBridgeMetalFrontend.mm textureOnSurface / DC CIVAC); the v77 private shadow
  (mplv&32) is off in the everyday args. Not ruled out for a surface format we refuse or a copy path, so it is still tested.
- Useful as checks: CGImageDestinationFinalize failure -> empty file; the IOSurface pixel format of the snapshot surface.

## v122e (2026-12-06)
- The user switched apps during the run: new scene snapshots of App Store (container) and Preferences (system) were written ~260 s,
  4 files each, **all 0 bytes**. Every scene snapshot of this boot is empty; launch images (DEFAULT GROUP) are written fine.
- Probe (child of hk-oslogd): CARenderServerRenderDisplay found, CARenderServerGetServerPort gave 0, **IOSurfaceCreate failed**
  (BGRA 2944x1840) before any render. Unknown whether the daemon's sandbox/entitlements or IOSurface itself; if apps' snapshot
  surface allocation fails the same way, that alone would give empty files.
- SpringBoard rows ran out at 215 s (cap 240 used by idleTimerDescriptor / widget intent rows), so nothing of the user's
  "shrinks, then returns to the app, no switcher" gesture was captured.

## v122f (2026-12-06)
- IOSurface probe (hk-oslogd child, uid 0, not sandboxed): IOServiceOpen(IOSurfaceRoot, type 0) -> 0xe00002e2 (kIOReturnNotPermitted);
  IOSurfaceCreate fails at every size (64x64 .. 2944x1840, global or not). So this daemon cannot make surfaces at all; the render probe
  never ran. Whether apps' snapshot surfaces hit the same refusal is not known (apps make backing-store surfaces, so they open it).
- **SpringBoard restarted at ~140 s** (the user's gesture time): SpringBoard[27] rows end at 130 s; at 144 s a new backboardd-named
  process [273] starts HID / boot UI (BKBootUIPresenter, Spinny overlay) and logs "SpringBoard:27 valid: NO", "pid=27 No such process";
  launch images later come from peer[275] (the new SpringBoard). The kernel's Mali client stays backboardd pid 57 (K-z5 at 301 s).
  v122b..e had no second backboardd / SpringBoard pid. Cause unknown: next, dump the crash reports (CrashReporter .ips) of that boot.
- Snapshots in this run: Preferences, Safari, MobileSMS scene snapshots again 0 B; launch images fine.

## Static path (DSC 21H461, 2026-12-06)
- App side: UIKit `_UISceneSnapshotBSActionsHandler` -> FrontBoardServices `FBSSceneSnapshotRequest performSnapshotWithContext:` ->
  `_FBSSnapshot _synchronizedCaptureWithCompletion:` -> QuartzCore `CARenderServerCreateSnapshots` with kCASnapshotMode
  IncludeContextList, DisplayName, ContextList (context ids + base transform), Origin, Size, FormatWideGamut (from the display's
  colorGamut), FormatOpaque, MapCacheAttribute. The render server makes the IOSurface and renders it; `_FBSSnapshot IOSurface/CGImage`.
- SpringBoard: FrontBoard `FBSceneSnapshot` (wraps `_FBSSnapshot`) and SplashBoard `XBApplicationSnapshotManifestImpl
  generateImageForSnapshot:dataProvider:...` / `+[XBApplicationSnapshot dataForImage:withFormat:]` write the file.

## v122g (2026-12-06): render server texture log on
- texture-log lines: 2003 seen, **0 refused**. My filter kept plain (non-surface) textures, which filled the 150-row share by ~100 s,
  so the snapshot-time surface textures were not kept. Only 2 non-BGRA surface textures (L008 900x150, 420f 3416x3416 wallpaper).
- App side logs: "Performing snapshot request (type 1)" -> "Snapshot request complete" in ~200 ms, no error (one "anulled" cancel).
- SpringBoard 89.82 s: "[com.apple.AppStore] Group sceneID:com.apple.AppStore-default deleting container with no valid snapshots"
  -> the switcher shows the launch image group (white).
- **Apps are relaunched**: AppStore pid 255 -> 258 -> 276, Preferences 260 -> 277 within 30 s; no jetsam (jetsam=1 constant, free
  ~60k pages). Cause unknown (runningboardd rows capped at 8). The user may also have closed them in the switcher.
- The stream hit its row limit at ~125 s (SpringBoard 282 rows by 89 s, tex 150), so the user's later gestures were not captured.

## v122h (2026-12-06) and stop
- Probe: IOServiceOpen(IOSurfaceRoot) from hk-oslogd (uid 0, not sandboxed) -> 0xe00002e2 (not permitted); every IOSurfaceCreate
  (64x64 .. 2944x1840, global or not) FAILED. The texture-log switch was removed at 60 s (ok).
- Texture log: 2009 lines, 0 refused, 6 surface shapes, none new after 77 s. Snapshot surfaces of the screen's shape
  (2944x1840 BGRA) would be deduplicated, so this does not prove no snapshot surface was made.
- Gesture (Safari, 69.22 -> 69.44 s, 0.22 s): `Home Gesture Modifier - Final Response: HomeScreen (4), Reason:
  HomeByUnconditionalOrVerticalMotionVelocityThreshold` -> went home by velocity, not to the switcher. Cover sheet dismiss at 63.7 s
  logged an average velocity 3755 pt/s where position/time give ~1700 pt/s: touch timestamps may inflate velocity (one sample only).
- My mistake: the SpringBoard word filter had "watchdog" and "error", which match nearly every row ("(watchdog: none)",
  "lookupHandleForKey:error:"), so the SpringBoard cap (300) ran out at 70 s and the later app gestures were not captured.
- Snapshot files still 0 B for scene snapshots (Safari, Settings); launch images fine but flat white.
- CrashReporter: 3 backboardd .ips with this-boot-like names (16:01:04 x2, 16:01:30); clock jumps make "this boot" uncertain; content not read.
- **The user stopped the thumbnail investigation on 2026-12-06.** Next if resumed: fix the word filter, always keep the
  `Final Response` rows and touch position/velocity/timestamp rows, and read the backboardd .ips bodies.
