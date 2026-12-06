# Results of v79 / v79a (2026-12-03 12:53 to 13:06, m8g page swiping, 300 s, STOP → back to Android via PSCI)
- In both, the UI did not come up.
  - The K-fb at 210 s is a diagnostic screen with colored bands and large digits on a black background, not the home screen.
  - There are 0 `pl:` lines (neither sdb nor gt).
- Presumed cause: the stderr tap (a pipe and a reader thread) or BIFROST_MESA_DEBUG=statsfull stopped backboardd or the plugin early on.
- The kernel was healthy and stopped at 300 s with STOP.
- Next: do the shader analysis offline on the PC. Produce SPIR-V with metal2vulkan and gather statistics with Mesa's Valhall compiler. Then build the fixed version v79f.
