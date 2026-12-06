# v10 run 1 (2026-11-30 13:13:07, boot_a = loader-payload-boot_a-full-v10.bin 26ef3365…, run 9616a1d0ed5d, nonce d442635227a59945)

**Result: full success. The tablet returned to Android by itself, with no button press, and this run's log was kept.**
- Reboot at 13:13:07. Android was back (boot_completed) at 13:15:41. The user only unplugged and replugged USB.
- bootreason `reboot` (a warm reset). expdb head still 0 (no AEE/watchdog route). pstore pmsg holds this run (collect10: 1045 lines after the run ID).
- Chain in the ring, in order:
  1. DarwinBoot TOPRGU arm ×2;
  2. K0a, K0b (DarwinEnter);
  3. K-entry, K1 … K13;
  4. launchd pid 1 and HAKIOS-INIT heartbeats;
  5. `STOP: observation limit, 60 s` and `reset: PSCI SYSTEM_RESET (...) ; TOPRGU backstop armed`;
  6. no "returned" line.
- **Verified on hardware (new):** PSCI SYSTEM_RESET issued by XNU at EL1 resets the TB375FC warm. DRAM and the pmsg ring are kept, and Android boots normally.
- Not exercised: the TOPRGU backstop expiry after the FD (entry B), and the DarwinBoot pre-K1 watchdog (no hang occurred).
- Files: run-records.txt, pmsg-ramoops-0, expdb-0-1M.bin (head zero), bootreason.txt.
