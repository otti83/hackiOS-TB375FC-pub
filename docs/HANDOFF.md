# Handoff (as of 2026-12-06)

The big picture for whoever continues this project, or reuses it in another one. Details are behind the links.
Short "facts and lessons" notes are in [knowledge/](knowledge/), kept during the work, one per file.

## 1. How it fits together

```
power → BROM → preloader → LK (Lenovo stock, reads boot_a)
  → loader (src/loader-xnu-kernel-mtk-helio: LK starts it as a "Linux kernel"; it unpacks UEFI at EL2)
  → UEFI (an FD based on Mu-Silicium + DarwinBoot: the device repository's fd-patches, src/UniXNU-hakios/untracked/drivers/DarwinBoot)
  → XNU (apple-oss-distributions/xnu + the device repository's patches/xnu/series + the drivers in package/*)
  → launchd → the iPadOS 17.7.11 (21H461) user space (the hakios area on UFS, 48 GiB)
```

- boot_a (64 MiB) receives one image: "loader + payload (UEFI, XNU, boot-args and the GPU add-on)". The Android side (lk, vbmeta,
  super, the Android part of userdata) is untouched; Android is the recovery and work environment.
- boot-args must stay under 1000 bytes (a limit of LK's menu), which is why the names are short (`hfb`, `htsyn`, `hcs`, `mpre` …).
  Their meaning is in the driver sources of the device repository and in each version's notes.
- The kernel field of the payload holds at most 54,231,360 bytes; too much diagnostic code does not fit (v121b trimmed some).

## 2. Build environment

| Where | What for |
| --- | --- |
| WSL `UniXNU-Build` (Ubuntu), `/root/stage2/` | UniXNU, XNU, the device repository, GPU (mesa, metal2vulkan, Metal plug-in), kernel builds |
| WSL `Ubuntu-24.04`, `~/hakios/xnu-kernel-mtk-helio` | The loader; makes the boot_a image (`loader-payload-boot_a-full-<version>.bin`) |
| Windows `C:\Users\<user>\Desktop\HakiOS` | Documents, logs, device scripts (Git Bash and adb) |
| NAS `I:\hakios-build\` | The IPSW (21H461) dmg, the iPadOS root image, the Data seed |
| NAS `I:\hakios-archive\<date>\` | Older builds moved off the PC (with sha256) |
| Mac | Only steps that need macOS (`scripts/mac/`) |

Bring your own Apple SDK (iPhoneOS.sdk) and IPSW; they are not here. The DSC was analysed by opening the dmg with apfs-fuse
(`tools/pipeline/dsx.py`, `callers.py` …).

## 3. Building and testing one version (v95 and later)

1. **Change**: the device repository (`package/`, `patches/xnu/`, `scripts/`) or the Metal plug-in (`src/gpu/metal-plugin`; per-version
   changes are applied by Python patch scripts)
2. **Build**: `tools/pipeline/fps117.sh` does it all (see `run122h.sh` for an example)
   - plug-in build → its cdhash into the owner trust bundle → the bundle's sha pinned in `board.toml` → commit in the device repository
   - kernel (`/root/stage2/<version>-kbuild.sh` → `unixnu build kernel -D device-tb375fc-17`)
   - add-on (the GPU plug-in and the daemons overlaid on `/usr/bin` / `/usr/sbin`)
   - payload (`mk-<version>.sh` made from `tools/windows-stage/stage2-out/payload-v116/mk-v116.sh`)
   - boot-args edits (`setm8g.sh`)
   - candidate image script (`tools/windows-stage/stage2b-out/fd/sources/NNN-candidate-<version>.sh`, run in Ubuntu-24.04)
3. **Device**: `bash scripts/device/run/runcollect.sh <version> <previous version>`
   - from Android (root, Magisk): `dd` into boot_a → read back and compare sha256 → boot request → reboot → XNU runs for a set time
     and ends itself → back in Android → the pmsg (ramoops) is collected into `logs/stage2b-<version>-run1/`
4. **Restore**: push `write-v114p.sh` to the tablet, run it with su, expect `MATCH`
5. **Read**: `run-records.txt` (`K-` lines are the kernel, `ox<n>|` are iOS logs from hk-oslogd). Screens:
   `python tools/fbshot.py run-records.txt <dir>` writes PNG files. For early lines, read the full `pmsg-ramoops-0` on the tablet

One round takes 10–15 minutes (kernel build 2–8 minutes, device run 300 s).

## 4. Diagnostic tools (made here)

- **pmsg / ramoops**: the only way kernel logs get back to Android; collected at the end of each test (a 512 KiB ring: early lines
  get pushed out by busy runs)
- **K-fb thumbnails** (`hfb`) and **synthetic swipes** (`htsyn`, `htpg`): show the UI state with nobody at the tablet
- **hk-oslogd** (`package/oslogd/hk-oslogd.mm`): reads every process's os_log and sends it to pmsg through the kernel. It runs as launchd's
  `IOMFB_FDR_Loader` job from the `hosl=1` `/usr/bin` union. Use it first for any user-space question
- **Mali timeline** (`mali-timeline=1`) and the plug-in sampler: GPU and drawing times
- **expdb**: the AEE dump after a watchdog return; save it, then zero its first 4 KiB

## 5. Key facts and lessons (excerpt; more in knowledge/)

- **Boot path**
  - LK's boot loop was really caused by a missing vbmeta ([BOOTLOOP_ANALYSIS.md](BOOTLOOP_ANALYSIS.md))
  - Set TOPRGU MODE to **0x2200007D** (the preloader's own value); 0x81 hangs
  - BROM gives about one second of writing; a whole 64 MiB partition does not fit ([RECOVERY.md](RECOVERY.md))
- **CPU**
  - In Mach-O inline asm `;` starts a comment. That produced a fake "counter drift" that was chased for days
  - IPIs arrive as SGIs once the ArmCpu asm was fixed
- **GPU**
  - memattr must be 0x8f (panthor's non-coherent value), otherwise compute results are wrong
  - GPUEB drops back to its lowest OPP after COMMIT through its own DVFS; pin it with FIX_TARGET_OPPIDX (265 → 820 MHz)
  - Pinning host BOs dead-locked the driver; kIOMemoryPersistent fixed it
- **UI**
  - The home-screen hitch was broken widgets, not the CPU
  - Widgets were white because bindfs returned no volume UUID; fixed by `hakios-bindfs-uuid.patch`
  - Measure fps from the command-buffer intervals while drawing, not from the K-flip count (drawing already runs at 60 fps)
- **launchd**
  - It uses its job cache and never reads files overlaid in LaunchDaemons. Add a daemon by replacing an existing job's binary
- **Android**
  - Reading debugfs panics it. Don't
- **Wi-Fi**
  - INIT_ATF_DATA and AFE_SW_PATCH returning -1 is normal
  - Map only 1 MiB of the DMA window (`io_submap` cannot be freed)
- **Clock**: the RTC is the MT6685 (SPMI SID 9). `IOPlatformExpert::getGMTTimeOfDay` is an empty stub, so we set the time ourselves

## 6. Open problems and next steps

| Problem | State and next step |
| --- | --- |
| App-switcher thumbnails are white | Snapshot files are 0 bytes. The app reports its snapshot as complete, but the render server makes no content. IOSurfaceRoot cannot be opened even from uid 0 (0xe00002e2). [notes/display/app-snapshots.md](../notes/display/app-snapshots.md) |
| A swipe does not enter the switcher | SpringBoard decides "velocity over the threshold" and goes home. The touch timestamps may inflate the velocity (one sample only) |
| Wi-Fi from iPadOS | In-kernel association up to a DHCP OFFER. Apple80211 port plan: [notes/wireless/a80211-port.md](../notes/wireless/a80211-port.md) |
| Bluetooth from iPadOS | Up to HCI and the replaced bluetoothd. [notes/wireless/bluetoothd-17-bridge.md](../notes/wireless/bluetoothd-17-bridge.md) |
| Charging | Write stage on hold. [knowledge/charging-review-gate.md](knowledge/charging-review-gate.md) |
| Zero-copy display (M4U) | Plan only. [notes/display/m4u-plan.md](../notes/display/m4u-plan.md) |
| Buttons | Needs the HID button device published and the PMIC write-1-to-clear |

## 7. Working rules that were kept

- Look for existing implementations first (same device → same SoC → other XNU work → Linux → OSS). Discuss before any large own
  implementation ([DRIVER_POLICY.md](DRIVER_POLICY.md), [knowledge/reuse-first-driver-policy.md](knowledge/reuse-first-driver-policy.md)).
  No own GPU driver, shader compiler or Metal translation
- Changes to the boot path or the reset path get an external review before a device test; payload-only changes are tested right away
- Do not repeat runs only for statistics; batch several safe changes into one version
- Record the source and commit of every reused driver in [DRIVER_PROVENANCE.md](DRIVER_PROVENANCE.md)
