# v26b run 1 (2026-12-01 14:26, unattended): mali=3 (m2: command stream)

- run `05581ed61de3`, boot_a `668a4873…` (same kernel as v26; only the boot argument changed to `mali=3`). Ending: 600 s -> PSCI -> Android (14:37).
- **m2 PASSED**: the groups and streams started and executed 2 jobs. The values written by the GPU match the expected ones (0x600dcafe/0x12345678 and 0x600dcaff/0x23456789).
