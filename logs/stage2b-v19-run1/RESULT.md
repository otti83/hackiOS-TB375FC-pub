# v19 run 1, unattended (2026-12-01 00:15, boot_a = v19 21fc63c6…, entry o)

**MILESTONE: the first iPadOS graphics on the tablet's screen.** The user saw the SpringBoard boot spinner (a spinning wheel), which kept going until STOP at 600 s. Then PSCI back to Android.

From the log:
- `TB375FC DISPLAY: GOP display registered (2944x1840 at 0xfc16f000, rowBytes 11776)`, then IOMobileFramebufferUserClient map_display_type and power change, then `screen: the GOP framebuffer is handed to the iOS display`.
- sirius skip-setup wrote 4 plists (status 0). The launch policy is 0. The MKB user session is "mobile", so the keystore stand-in answers.
- **backboardd (pid 57) crashed once:** `EL0 abort pc=0x1a99c5904 lr=0x1a99a5a30 esr=0x82000007` (instruction abort, translation fault L3) with far = pc, slide 0x9798000. This is an instruction fetch from a shared-cache page that could not be mapped (page-in or code-signing failure?). exit rv=0x9, reason 1/0x4.
- No SpringBoard crash lines this time. SpringBoard appears to wait forever behind the spinner.
- UFS store: transport ok, io_errors=0, writes 168 → 2,349. But `store state=2 header=0`, while v18d showed state=3 header=1. To be checked.
