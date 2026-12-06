# v29 run 1 result (2026-12-01 21:02 -> back to Android at 21:13)

- Image: `loader-payload-boot_a-full-v29.bin` (sha256 `5364a22f…`). Entry `g` + `mali-diag=1`, reviewer SIGN-OFF (4 recommendations not yet applied).
- Ending: 600 s STOP, then PSCI, then back to Android.

## Diagnostic results
| Step | Result |
|---|---|
| D1 right after the fence | 1008/1024 wrong (same as v28; only line 5 = words 80–95 is correct) |
| D1 after 200 ms | unchanged |
| D1 after DC CIVAC on the CPU side | **0 wrong**: DRAM held the correct values |
| D3 after the kernel cleaned the GPU L2 and LSC | 0 wrong (cannot be told apart, since it comes after the CIVAC in D1) |
| D4 same computation again | 1024 wrong |
| D5 new GPU-side uncached buffer | 1024 wrong |
| D6 memattr index 1 = 0x8f (the value panthor uses for non-coherent) | **0 wrong** |

- Registers: COHERENCY_ENABLE = 0, L2_CONFIG 0x130000, ASN_HASH 0, no faults, memattr of AS0 and AS1 is 0x4c4c4c4c9c4c9f4c.
- Verdict: the computation became correct with memattr 0x8f. We went straight on to the next tests:
  - `compute OK`
  - `host-pointer import OK` (VK_EXT_external_memory_host)
- Interpretation: the GPU writes to DRAM correctly. But with the 0x9f setting (for a coherent GPU) it is not consistent with the CPU caches, so the CPU sees stale values. With 0x8f they agree. Not yet distinguished: whether what helped in D6 was the value change or the AS reconfiguration itself (reviewer recommendation 2).

## Remaining failure
- **graphics: `vkWaitForFences -> 2` (timeout) when drawing 64×64**. Pipeline compilation passed. Either the tiler or the fragment job did not finish.
- cpu-bench: core 0 only (as expected, since cpus=1).

## Next (v30)
1. Make memattr index 1 equal to 0x8f from the start (when non-coherent; same rule as panthor).
2. Investigate the graphics timeout: CS and CSG state, tiler heap OOM, fragment handling.
