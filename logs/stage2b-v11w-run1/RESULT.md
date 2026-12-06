# v11w run 1, unattended (2026-11-30 15:23:29, boot_a = v11w f367ad93…, default entry w: wfi=1 hakios-idle=1, run 16af7ca1698c)

**Result: SUCCESS. The idle WFI works on the TB375FC.**
- The first WFI was executed at k3=2 s and returned after 12.8 ms, woken by an interrupt.
- From then on: `idle: wfi≈60/s idle=99% irq≈60/s`, for 60 s. launchd pid 1 ran and the heartbeats continued.
- STOP at 60 s, then PSCI SYSTEM_RESET, then Android 146 s after the reboot (bootreason reboot, expdb head 0, pmsg kept, 1053 lines).
- **Verified:** with cpus=1, a WFI on the last running core does not hang the MT6897. The hardware CPU power control did not power the core down, and the timer interrupt wakes it.
- **Root cause of the old 100% spin:** SIGPdisabled is never cleared with cpus=1 (no IPI arrives), so cpu_idle never reached WFI. The hakios-idle=1 bypass fixes this.
