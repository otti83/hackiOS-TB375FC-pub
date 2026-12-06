# v26 run 1 (2026-12-01 14:13, unattended): Mali stage 2 (CSF firmware and MCU boot)

- run `82a43378aa94`, boot_a `783a38ee…`, kernel `32ca0578…`. Booted with `mali=2`, on Ken-u/Mali `7167b67` with HakiOS patch 1 applied.
- Ending: 600 s -> PSCI -> Android (14:24). No panic.

## Mali (`mali:` lines)
- **Power**: MFG1 was turned on by `mt6897_gpu_power_on()` of Mt6897GpuPower and left on ("MFG1 up and kept on").
- **Identification**: GPU_ID 0xb8a31030 (arch 11.8.10, product 3, version 1.3). VA is 48 bits, PA is 40 bits. AS is 0xff. shader is 0x130012, stack is 0x33. coherency features is 0x1.
- **Reset and L2**: soft reset OK, L2 power-on OK.
- **Measured clock**: 391,152 cycles in 21 ms, i.e. **18 MHz**. Whether the initial OPP of GPUEB is low or the counter is handled differently will be investigated.
- **Firmware**: CSF binary header is 0.3, 290,816 B. 7 sections mapped (the section for protected mode was skipped), page tables are 36 KiB. AS0 is enabled.
- **The MCU booted** (MCU status 1, global interface interrupt present).
- **CSF interface v2.5.0**: 8 groups, 8 streams per group. global config and ping are **ACKNOWLEDGED**.
- -> **GPU stage 2 passed.**

## Other
- Touch: firmware write OK. The synthetic swipe was also sent. The home screen thumbnails are in `fb/`.
