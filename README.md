# hackiOS-TB375FC — iPadOS 17.7.11 on the Lenovo Xiaoxin Pad Pro 12.7 (TB375FC / MT6897)

This repository holds the **sources, patches, analysis, test logs and procedures** of a project that ran Apple's XNU kernel and the
iPadOS 17.7.11 (21H461) user space on the Lenovo TB375FC, an Android tablet with a MediaTek Dimensity 8300 (MT6897)
(2026-11-27 .. 12-06). It is written so that other projects and other people can continue the work.

> **Left out on purpose:** build outputs (kernels, boot_a images, add-ons, the mesa build), Apple files (IPSW, SDK, DSC, stock
> binaries), Lenovo / MediaTek files (preloader, LK, stock boot_a, DA, firmware), the Wi-Fi NVRAM and connection settings
> (MAC, SSID, password), and clones of other people's repositories (their sources are listed in
> [docs/THIRD_PARTY_CLONES.md](docs/THIRD_PARTY_CLONES.md)). Those stay with the author (WSL and NAS).
>
> **Language:** everything written for this project is in English. The detailed notes and logs were written during the work and read as working notes.
>
> **Third-party material is marked as such:** `third_party/reference/` holds documents of another HakiOS port (source and commit in its
> `SOURCE.md`); `third_party/mt6897/` is Lenovo's device tree, decoded; the patches in `src/UniXNU-hakios/patches/` and `src/gpu/` keep
> their upstream authors (names and e-mail addresses in the patch headers) and upstream text, some of it in Chinese or Japanese.

## 1. What works (2026-12-06)

| Area | State |
| --- | --- |
| Boot path | LK → (own) loader → UEFI (Mu-Silicium + DarwinBoot) → XNU. Only boot_a is replaced; Android stays intact |
| Auto-return | Every test ends with PSCI SYSTEM_RESET, or the watchdog (TOPRGU MODE 0x2200007D) if the CPU hangs, and comes back to Android. Tests run unattended |
| CPU | 8 cores (A510×4 + A715×4), cpufreq-hw at 1.7 / 2.4 / 2.5 GHz, LVTS thermal guard |
| Storage | UFS (HS-G4, 2 lanes). The iPadOS root and a persistent Data volume in a 48 GiB area cut from userdata |
| Display | GOP framebuffer, two buffers flipped by OVL |
| GPU | Mali-G615: power and DVFS through GPUEB (fixed 820 MHz), CSF firmware, Mesa 26.3 PanVK (Vulkan), a Metal plug-in on metal2vulkan; backboardd composites on the GPU |
| UI | Lock screen → unlock → home screen. Page swipes run at 60 fps while animating (v117a). The first-swipe hitch went from 3 frames to 1 with render pipeline pre-creation (v121) |
| Touch | NT36532 (SPI2); the IC firmware is written at each boot |
| Battery, backlight, clock | Fuel gauge (MM8013), backlight (posing as AppleARMBacklight), RTC (MT6685 over SPMI) sets the real time |
| Wi-Fi | CONNSYS power, firmware, scan, WPA2 association and a DHCP OFFER (in-kernel probes). The Apple80211 layer is unfinished |
| Bluetooth | BGF power-on up to HCI_Reset; bluetoothd replaced through a /usr/sbin union (v114) |
| Charging | Read-only. The write stage did not pass the safety review and is on hold (Android charges the tablet) |
| Open | App-switcher thumbnails are white (snapshots are 0 bytes); a swipe goes home instead of into the switcher (velocity decision). Investigation stopped on 2026-12-06. [notes/display/app-snapshots.md](notes/display/app-snapshots.md) |

**Final demo (v123, 2026-12-06):** 8 cores online at 2 s, automatic unlock swipe at 150 s, 20 home-screen page swipes at
160–179 s (46–51 frames per second including the pauses between swipes), app switcher at 270 s, automatic return to Android at
300 s, with nobody touching the tablet. [logs/stage2b-v123-run1/RESULT.md](logs/stage2b-v123-run1/RESULT.md) (screen thumbnails in `shots/`).

The everyday image was **v114p** (with BT); the next candidate was **v121b** (pipeline pre-creation). Per-version records:
[docs/STATUS.md](docs/STATUS.md), [notes/](notes/), [logs/](logs/) (`stage2b-<version>-run<n>/`).

> **Project closed on 2026-12-06; the tablet is back to stock Android (locked).** See [docs/CLOSING-2026-12-06.md](docs/CLOSING-2026-12-06.md).

## 2. Read first (in this order)

1. [docs/HANDOFF.md](docs/HANDOFF.md) — the big picture: layout, build flow, device test flow, safety rules, lessons
2. [docs/knowledge/](docs/knowledge/) — short "facts and lessons" notes kept during the work (one per file, English)
3. [docs/RECOVERY.md](docs/RECOVERY.md) — how to get back when the tablet no longer boots (fastboot / BROM). **Read before touching a device**
4. [docs/STATUS.md](docs/STATUS.md), [docs/DRIVER_PROVENANCE.md](docs/DRIVER_PROVENANCE.md), [docs/DRIVER_POLICY.md](docs/DRIVER_POLICY.md)
5. [docs/FEASIBILITY-README-2026-11-28.md](docs/FEASIBILITY-README-2026-11-28.md) — the feasibility study before the work (device specs, boot chain)

## 3. Layout

| Path | Contents |
| --- | --- |
| `src/device-tb375fc-17/` | **The core**: the UniXNU device repository. Drivers (`package/`: UFS, Mali, GPU power, touch, battery, backlight, Wi-Fi, BT, RTC, hk-oslogd …), the XNU patch series (`patches/xnu/series`), DTS, FD patches, build scripts. |
| `src/UniXNU-hakios/` | Changes to UniXNU (the framework): the upstream base (`BASE.txt`), 275 commits as patches, uncommitted diff, DarwinBoot |
| `src/loader-xnu-kernel-mtk-helio/` | The loader LK starts (changes to oosexgang/xnu-kernel-mtk-helio; branches `mt6897` and `mt6897-uefi`) |
| `src/xnu-hakios-early/` | Early SMP experiments on XNU (today's kernel changes are the device repository's `patches/xnu`) |
| `src/gpu/` | The Metal plug-in (`metal-plugin/`: Objective-C++ front end and Rust bridge), 13 mesa (PanVK) patches, metal2vulkan changes (diffs), gpu-test, MaliMetal |
| `docs/` | Policies, procedures, state, studies; `knowledge/` holds the lesson notes |
| `notes/` | Investigations and review records per area (display, gpu, wireless, storage, power, cpu, basics …) |
| `logs/` | Device test logs. `stage2b-<version>-run<n>/RESULT.md` is the conclusion; `run-records.txt` / `pmsg.txt` the raw log |
| `scripts/` | Device operation (`device/run/`: write, boot request, log collection, restore), WSL setup, Mac |
| `tools/` | Analysis tools (`fbshot.py` turns log thumbnails into PNG, `htparse.py` …), `wsl-stage2/` (per-version kernel builds and test scripts, disassembly helpers), `windows-stage/` (small scripts and logs of each stage) |
| `tools/pipeline/` | The build-and-test pipeline scripts of the later versions (v95 and later): `fps117.sh` builds plug-in, kernel, add-on and payload; `run122h.sh` / `mk123.sh` are examples; DSC analysis helpers (`dsx.py`, `callers.py`, `xr4.py` …) |
| `third_party/reference/` | Third-party documents kept for reference, with their source (not our work) |
| `third_party/mt6897/` | Lenovo's device tree, decoded (for analysis) |

## 4. Safety rules that were kept

- Write **only boot_a**, and always read it back and compare the sha256. Never write lk, dtbo, vbmeta, preloader, seccfg or slot B
- Every test must **end by itself** (success, panic or hang alike return to Android with the logs kept)
- After a test, put the everyday image (v114p) back into boot_a
- When the user enters fastboot / BROM for recovery, write only an image that boots Android (never chain a test image)
- Do not read Android's debugfs (MediaTek nodes panicked Android)
- Charger writes are on hold
- Never publish Apple or Lenovo files, the device serial or Wi-Fi secrets

## 5. Main sources reused

UniXNU (UniXNU/UniXNU), oosexgang/xnu-kernel-mtk-helio, Ken-u/Mali and MaliMetal (Mali-G610 CSF driver for XNU), Mesa (PanVK),
steelbrain/metal2vulkan, Mu-Silicium, buntos-TB375FC (Linux on the same tablet), ShengUfs / billyham07 (UFS).
Details and commits: [docs/DRIVER_PROVENANCE.md](docs/DRIVER_PROVENANCE.md), [docs/SOURCES.md](docs/SOURCES.md), [docs/THIRD_PARTY_CLONES.md](docs/THIRD_PARTY_CLONES.md).
