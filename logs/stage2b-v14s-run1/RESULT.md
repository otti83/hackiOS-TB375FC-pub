# v14s run 1 (S1), unattended (2026-11-30 17:21:45, boot_a = v14s f86f9bd4…, run 0bf647d538b9)

**Result: SUCCESS.** All the S1 values were read. The boot returned via PSCI in 146 s, and the GPT read still matches.

| Item | Value | Meaning |
| --- | --- | --- |
| MCQCAP after HCE | 0x0 | Legacy doorbell only (as planned) |
| AHIT | 0x0 | Auto-hibern8 off |
| PA_CONNECTEDTX/RXDATALANES (0x1561 / 0x1581) | 2 / 2 (local = peer) | **2 lanes** wired (billyham07's 2/2 is right; LK's "1 lane" print is the active count) |
| PA_ACTIVETX/RXDATALANES (0x1560 / 0x1580) | 1 / 1 | After link startup only 1 lane is active (PWM default) |
| PA_PWRMODE (0x1571) | 0x55 | SLOWAUTO / SLOWAUTO |
| PA_TXGEAR / RXGEAR (0x1568 / 0x1583) | 1 / 1 | PWM-G1 |
| PA_HSSERIES (0x156a) | 1 | Series A (Rate B is set during the HS switch) |
| PA_MAXRXHSGEAR (0x1587) | 4 (both sides) | **HS-G4 is the target** |
| Device descriptor | wSpecVersion 0x0310, wManufacturerID **0x1CE (Samsung)**, bNumberLU 3 | UFS 3.1 Samsung, so apply the Samsung quirk (PA_TACTIVATE=6, PA_HIBERN8TIME=10) |
| Unit descriptor of LU2 | enabled, not write-protected, block 2^12 = 4096 B, count 0x1dcb000 = 31,240,192 | Matches READ CAPACITY and Android |

S2 implications:
- Switch to 2 lanes, HS-G4 Rate B (FASTAUTO HS-G1B first, then FAST G4), with the Samsung quirk.
- Use legacy doorbell queueing.
