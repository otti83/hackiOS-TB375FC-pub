# v9 run 1 (2026-11-30 10:24:51, boot_a = loader-payload-boot_a-full-v9.bin 783f12ac…, nonce d5e14c45694edc65)

Result: SUCCESS to launchd pid 1 + heartbeat [#14] + STOP observation limit at 150 s. Photo: final-screen.jpg.

- Bands: green, blue, magenta.
- Left column (new in v9): `K0a DarwinBoot: window, own code and green band cleaned to PoC (pmsg)`,
  `K0b DarwinBoot: MMU off, ic iallu, branching to the kernel (pmsg)`, then K1..K13 as in v7, bsd_init, vfs_mountroot,
  exec pid 1 launchd accepted, HAKIOS-INIT running, heartbeat [#14], red `STOP: observation limit, 150 s after the pulse start (K11)`.
- Status: `[HAKIOS v7] STOPPED: observation limit ... | watchdog off, screen frozen | t=150s irq=8954 pc=0xfffffff0079a6a68 pulse=149 wdt-kick=200 wfi=0 k3=151`
  (banner still says v7: cosmetic, not updated in the payload).
- K-entry is pmsg-only; pmsg was lost (see below).

## Afterwards (problem)
- Power+VolDown long-press did not power off while held; the tablet powered off by itself a little after the buttons were released.
  Android came up 10:31 (bootreason PowerKey). pstore: only `boot: Android` (DRAM lost), no pmsg, expdb head 0.
- The user has done this manual power-off many times and ordered: fix it properly with two reviewers reviews; no device tests until fixed.
