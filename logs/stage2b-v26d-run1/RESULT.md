# v26d run 1 (2026-12-01 14:52, unattended): mali=7 (m3, m3b, service exposure)

- run `4ab173e64cd8`, boot_a `ae13d392…`. Ended with 600 s → PSCI → Android (15:03).
- **m3 PASSED**: running jobs one at a time, ring wrap-around, 20 jobs with fences, 2 groups running concurrently, reuse of freed slots.
- **m3b PASSED**: through the user client: DEV_QUERY, VM_CREATE, BO_CREATE, VM_BIND, GROUP_CREATE, job submission, unmap and remap, rejection of a second client, rejection of destroying a VM that is in use, cleanup after the connection is closed.
  - DEV_QUERY result: gpu id 0xb8a31030, 8 groups × 8 queues, 96 registers, 16 scoreboards, shaders 0x130012, timestamp 13 MHz, FW 0x2050000.
- **Registered MaliService.** Sandbox permissions are granted to gpu-test, backboardd, SpringBoard and others.
- → **The kernel-side GPU driver is now in a state where it can accept user space (PanVK + MaliMetal).**
