# v36b build record (reducing the log volume of `m2`)

2026-12-02. The real device was not touched. Nothing was pushed. Baseline: `logs/stage2b-v36-run1` (v36 `m2`).
**Do not try this on the real device until the review is finished.**

## 1. v36 run 1 (`m2`)
- Stable for 600 s, returned via PSCI. No panic. 2 cores at t=2 s, IPI 2211/2211 at t≈40 s, both cores in WFI (idle 54-60 % in the second half).
- Home screen with wallpaper at t=540 s (shot 8). K-disp: 31 swaps, average copy 23.6 ms (v34: 33.8 ms).
- **The pmsg ring (512 KiB) overflowed**: not a single `mali: user:` line (st/ctc) from the plugin survived, and shots 0-7 were gone too. Nearly everything from t≈40 to 540 s was lost.

## 2. Estimate of the log volume (one 600 s run, ring contents)
Excluding the fixed region at the head of the ring (UEFI log and the start of boot, about 224 KiB), the rotating part is about 288 KiB.

| Source | `m2` in v36 | `m2` in v36b | Basis |
|---|---|---|---|
| K-fb thumbnails (1 image = 120 lines x about 160 B + header) | 9 images x about 19.8 KB ≈ **178 KB** | 3 images (shots 0, 7, 8) ≈ **59 KB** | surviving K-fb lines (120 lines, 19.1 KB) |
| K-touch2 raw dump (about 212 B per line) | up to 400 lines ≈ **85 KB** | up to 40 lines ≈ **8.5 KB** | 299 surviving lines = 63.6 KB |
| K-ipi/K-gicr (3-4 lines per occurrence, about 0.4 KB) | about 63 occurrences ≈ **25 KB** | about 13 occurrences ≈ **5 KB** | first 3 occurrences, step 7, base, otherwise every 10th -> every 60th |
| Total | about 288 KB (almost equal to the rotating part) | about 72 KB | |

-> About 215 KB less. This should leave room for the plugin lines, the `smp:`/`idle:`/`mem:` lines and the launchd lines.

## 3. What changed
| File | Content | Kernel |
|---|---|---|
| `package/Tb375fcTouchDiag.cpp` (+5/-2 lines) | (1) `htdump=N`: upper limit on the number of raw dump lines (default stays 400). (2) When `hfb` is greater than 1, it is the mask of the thumbnails to capture (bit s = shot s). `hfb=1` (default) captures all 9 as before, `hfb=0` captures none | changes (kernel component) |
| `patches/gen36b.py` (new) -> `hakios-ramoops-console.patch` | K-ipi/K-gicr repetition changed from every 10 pulses to every 60 pulses (as before for the first 3, when cpu1 reaches step 7, and when the base of the IPI SPI is determined) | changes (1 line) |
| `scripts/v36b-menu.sh` (new) | **Default `m2`** = v36 `m2` + `hfb=385 htdump=40` (385 = 0x181: shots 0, 7, 8 = t=230, 440, 540 s). **978 B** (limit 1000). The other entries are byte-identical to v36 in both arguments and title (`m` has no `hfb`/`htdump`, so it has 9 images and 400 lines, as in v34) | - |

## 4. Artifacts (§5)


## 6. What to check in the review
1. The extended meaning of `hfb` (1 = all, 2 or more = mask) and `htdump`. The default values are unchanged.
2. K-ipi/K-gicr every 60 pulses (this also affects `s`/`s4`/`sg` and others).

## 5. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v36b.bin` (also copied to `artifacts/images/`)  sha256 **`9a8426a005e8efde6faea740efe2ee58eeeb945fdc955aa2728b54b5dac703f4`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v36b.img`  sha256 `b930233adb5eb889d7e7a17e45919a41c3cc3ae58b4087fca86b3607b32894a1` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after expansion **53,303,696 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v36b/payload.img`  sha256 `3ce14f85e32b5109c3b0e4338df5b724d035306a49a1b8623738e5ab298d3c59` (free space 2,658,304 B). Kernel inside: `e1f1a1ff…`. `m2` is 978 B, the other 17 entries are identical to v36 (confirmed with mk-v36b.sh) |
| Kernel | `stage2-out/kernel-v36b/kernel.macho`  sha256 `9b9ea96b1fb5aaa4eaa1c71d91f3853478908f2f4bbc7bee636f9dc33f041c41` (the board's ArmCpu stays as in v36) |
| Loader/FD | unchanged |
| Commits | device-tb375fc-17 **`7f5b6e2`**, xnu-hakios `hakios/v36b-smp` `aeb748d` |

Scripts: `stage2-out/v36b-gen.sh`, `/root/stage2/v36b-kbuild.sh` (`156-kernel-v36b.log`), `stage2-out/payload-v36b/mk-v36b.sh` (`156d-payload-v36b.log`), `stage2b-out/fd/sources/103-candidate-v36b.sh`.
