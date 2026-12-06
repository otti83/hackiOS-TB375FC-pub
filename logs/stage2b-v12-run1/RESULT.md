# v12 run 1, unattended 10-minute long run (2026-11-30 15:33:21, boot_a = v12 edbfc917…, entry w: wfi=1 hakios-idle=1 stop-after=600, run c0b5fe8800fe)

**Result: SUCCESS.**
- XNU ran for 600 s after K11 with idle at **99 %** the whole time. The last line reads `wfi=35315 irq=35656 pulse=590`, about 60 WFIs and interrupts per second.
- 59 heartbeats from launchd pid 1. No panic, stall or fault.
- STOP at 600 s, then PSCI SYSTEM_RESET. Android was back at 15:44:46, about 11.5 min after the reboot (bootreason reboot, expdb head 0). pmsg kept 1160 lines.
- **Verified:** the kernel runs stably for 10 min on one core with a real idle. This replaces the 100 % spin and its heat.
