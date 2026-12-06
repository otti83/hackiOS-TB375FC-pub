# v27 run 1 result (2026-12-01 17:27 → back to Android at 17:38)

- Image: `loader-payload-boot_a-full-v27.bin` (sha256 `c9249df0…`). Entry `g` (default), `mali=7 hakios-gpu-exec=1`, stall 150 s, STOP 600 s.
- Ending: at the 600 s STOP it returned to Android via PSCI SYSTEM_RESET. The head of expdb is still zero, and adb and root are intact.
- Records: `run-records.txt` (pmsg, 1670 lines), `console-ramoops-0`.

## Kernel side (mali=7)
- Power came on through the GPUEB IPI, and MFG1 came up too. GPU_ID is 0xb8a31030.
- The CSF firmware started (v2.5.0). Ping was ACKed.
- m3 and m3b passed, and MaliService was registered.
- The measured GPU clock is 18 MHz, the same as v26.

## User space (init = gpu-test)
- hakios-gpu-exec wrote `/private/var/evb10/gpu-test` (121168 B) and `libtiny.dylib` (33280 B) to the Data volume and replaced init. Log line: `exec pid=1 gpu-test`.
- **gpu-test: ALL OK**. All of the following operations succeeded from a user task:
  - Open MaliService
  - DEV_QUERY (gpu id 0xb8a31030, shaders 0x130012, 13 MHz, FW 0x2050000)
  - VM_CREATE, BO_CREATE
  - Map into this task (code 16 KiB, data 1 MiB)
  - GROUP_CREATE, map the syncobj page
  - **120 jobs on 3 queues**: 0 failures, average 216 us, worst 18.5 ms
  - HEAP_CREATE (tiler heap)
  - BO_DESTROY on another party's handle was rejected
  - Closing the connection cleaned everything up
- The mmap permission worked, and `libtiny.dylib` could be dlopen'ed (`tiny_answer(1) = 42`).
- `libvulkan_panfrost.dylib` does not exist yet (ICD=none), so the Vulkan test ended with exit 2, as expected.
- IOAcceleratorES and NativeMaliMetal.bundle do not exist yet, as expected.
- After that it stayed at `gpu-test: idle` and was stable until the 600 s STOP. Memory and UFS also showed no anomalies.

## Conclusion
The GPU driver can now really submit jobs from an iOS user process through the Ken-u/Mali UAPI. Next: build Mesa 26.3.1 PanVK (`libvulkan_panfrost.dylib`) for iOS, add it to gpu_files.inc, and run vk-test.
