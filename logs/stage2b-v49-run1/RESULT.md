# v49 run 1 results (2026-12-02 17:47 -> back to Android at 17:54. 300 s)

- Image: `loader-payload-boot_a-full-v49.bin` (sha256 `2f14c648…`). Default is `m8g`. Diagnostics are read-only. reviewer SIGN-OFF.
- Ending: STOP at 300 s. Back to Android via PSCI. 8 CPUs online, no panic. It did not hang even on the OVL1 read.

## Render server surfaces: **not physically contiguous**
| Surface | Size | Segments | Largest contiguous | Single contiguous range? |
|---|---|---|---|---|
| 0 | 21,667,840 B | 4,380 | 12 KiB | NO |
| 1 | 21,667,840 B | 4,483 | 12 KiB | NO |

-> It is not possible to hand these directly to the OVL without an IOMMU. Direct scanout needs an **M4U (MediaTek IOMMU) driver**.

## Display pipeline (OVL0 and OVL1)
| | OVL0 @0x14402000 | OVL1 @0x14602000 |
|---|---|---|
| STA / EN | 0x5 / 0x00e00001 | 0x5 / 0x00e00001 |
| ROI (height x width) | 0x730×0x5cb (1840×1483) | same |
| L0_PITCH | 0x2e00 (11776) | 0x2e00 |
| L0_ADDR | 0xfc16f000 (left half) | 0xfc1706d4 (right half, +0x16d4) |
| L1_ADDR | 0xfd647000 | 0xfd6486d4 |
| Enabled layers | 1 | 1 |

- The left and right halves are read separately by the 2 OVLs (dual DSI).
- **A second screen is set in L1_ADDR (0xfd647000 = 0xfc16f000 + 0x14d8000, i.e. one frame later)**. LK appears to have allocated two frames. Alternating the copy destination and switching L0_ADDR (double buffering) may be usable. The copy remains with this method, but tearing can be eliminated.
