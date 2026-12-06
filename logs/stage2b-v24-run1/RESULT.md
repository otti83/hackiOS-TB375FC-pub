# v24 run 1 (2026-12-01 13:41, unattended): GPU power-on and GPU_ID read

- run `181ba0cd7b31`, boot_a `d095d654…`, kernel `2796b50c…`. device-tb375fc-17 has the same content as `bcab7a7`.
- Ending: 600 s observation limit → PSCI → Android (13:53). No panic, and the head of expdb is still 0.

## GPU (`K-gpu:`, Mt6897GpuPower.cpp, `hgpu=1`)
| Stage | Result |
| --- | --- |
| MFG0 | SPM_XPU_PWR_STATUS 0x3, 2ND 0x3, SPM_MFG0_PWR_CON 0xc200224d. GPUEB is on |
| Before power-on | MFG_RPC_PWR_STATUS 0x01ff8120 (MFG1 off), MFG1_PWR_CON 0x3312 |
| magic | GPR13 = `0x02812969` (non-zero; a value left by the boot flow) |
| INIT_SHARED_MEM | Replied in 43.3 ms. Shared memory: +0 = 0xbabadada, power_control = 1, shader_present = 0x130013 |
| POWER_CONTROL(on) | Replied in 617 µs. Result = 1 (success) |
| After power-on | MFG_RPC_PWR_STATUS 0x01ff8122 (MFG1 on), MFG1_PWR_CON 0xc000220d, SLP_PROT_EN_STA 0xfff0fff0 → passed through the gate |
| **GPU_ID** | **`0xb8a31030`** (arch 11, consistent with Mali-G615) |
| Feature registers | L2_FEATURES 0x07130306, CORE_FEATURES 0x4, TILER_FEATURES 0x809, MEM_FEATURES 0x301, MMU_FEATURES 0x2830, AS_PRESENT 0xff, CSF_ID 0x04100412, SHADER_PRESENT 0x130012, TILER/L2_PRESENT 1, COHERENCY_FEATURES 0x1 |
| POWER_CONTROL(off) | Replied in 247 µs. Result = 0. MFG1 went back off |

- **GPU stage 1 passed.** The bus did not hang, and both the GPUEB and the Android side were normal.
- One observation: shader_present in shared memory is 0x130013, but the GPU register reads 0x130012. Core 0 may be excluded by the power state or by a fuse. This will be checked in stage 2.

## Touch (regression)
- The firmware write **failed** all 3 times. In stage 4 (the write) there were 4 bus errors.
  - A single transfer that never finishes (STATUS0 stays 0) occurs at a rate of about 0.8 %. The write consists of about 8000 transfers, so retrying the whole write rarely succeeded. In v23x it happened to succeed.
  - Fix: v25 retries each transfer up to 3 times.
- The synthetic swipe was sent, but the touch IC's FW was not running, so there were no real reports (54 HID frames, all from the synthetic swipe).
