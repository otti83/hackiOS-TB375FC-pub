# v13 run 1, unattended (2026-11-30 16:11:03, boot_a = v13 610cb1d5…, entry u: hakios-ufs=1, run 992bc86d39c0)

**The boot is fine** (idle, launchd, STOP, PSCI; back in 141 s). **The UFS probe stopped at its precondition check.**
- `CAP=0x55c7051f VER=0x400` (UFSHCI 4.0, 32 slots; the register block is clocked and readable) `MCQCAP=0`.
- `HCE=0 HCS=0`, and the UTRL/UTMRL bases are 0. **The controller is disabled when XNU runs.**
  - LK (or something before XNU) de-initializes UFS before the hand-off, as MTK LK does before booting Linux.
  - Our loader and FD do not touch UFS.
- Consequence: "reuse LK's initialized controller" is not possible. XNU must do the init itself:
  1. HCE enable;
  2. UIC DME_LINKSTARTUP with MTK's pre/post hooks;
  3. NOP OUT;
  4. fDeviceInit;
  5. then reads (a PWM gear is enough at first).
