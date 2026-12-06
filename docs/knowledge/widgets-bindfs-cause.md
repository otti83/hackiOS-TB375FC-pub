---
name: widgets-bindfs-cause
description: "White widgets root cause (2026-12-04) — staged apps' appex on the bindfs /Applications union get no platform, so LS can't link them to extension points"
metadata:
  node_type: memory
  type: project
  modified: 2026-12-04T18:03:14.258Z
---

2026-12-04: Widgets are white because the apps the kernel shows from /private/var/staged_system_apps through the bindfs read-only union over /Applications (v92 `owner-staged-apps`) are registered with `platform: #`. `-[FSNode initWithURL:flags:error:]` fails with -10813 on bindfs files (NSURLVolumeUUIDStringKey is nil there), so `_LSAddBundlePlugins` never parses LC_BUILD_VERSION. The extension-point lookup matches identifier + platform, so these plug-ins stay "raw". The 192 extension points themselves are registered. Root-volume plug-ins (Screen Time) link fine.

Fixed in v97e (2026-12-04; reviewer signed off on each step). patches/xnu/hakios-bindfs-uuid.patch makes bindfs return the volume UUID and keep the PERSISTENTOBJECTIDS and PATH_FROM_ID capabilities. CoreFoundation gives `_NSURLFileIDKey` only when the volume has PATH_FROM_ID. After the fix, lsd's missing-extension-point count went from 105 to 0, chronod finds the widgets, and the white tile turned gray-blue. v97f confirmed it: the widget extensions launch (GeneralMapsWidget, Tips, FindMy, Fitness), and a zoomed shot shows a drawn Maps card with one line of text. Its content is sparse because locationd isn't running (separate issue). 2026-12-05: v103b was the everyday image (sha 8050c1f6…); later that night v105 (= v103b + RTC clock, rtc-calendar-v105) replaced it. It is v98 with the bridge at opt-level 2 instead of "z", refuse_rebinds, and arch-11-only PanVK (needed for the boot-size budget). It reached 48.2 fps against v98's 44.9 (notes §25). The upgrade to metal2vulkan 963f0e64 is slower (41.9 fps even with the YCbCr fix); don't pursue it.
2026-12-04: **v98 is the new everyday image**: the v97f kernel plus the v87 args plus hch=1 and hsa=1, without hosl. It is written to boot_a, replacing v87.

**Why:** a lot of time went into lsd / AMFI theories before lsdiagnose showed the DB contents. The csstore is missing each boot only because native_ls_store_drop deletes it.

**How to apply:** the fix is either bindfs returning volume attributes (a kernel change, which needs reviewer sign-off) or installing the staged apps without bindfs. Use lsdiagnose with the csstore path through a pty (hk-oslogd v96v+) to check the DB. Details are in notes/display/widgets-white.md §10. Related: ios-log-reader, widgets-cause-hitch
