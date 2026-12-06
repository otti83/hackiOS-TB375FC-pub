# Result of v54b run 1 (2026-12-02 20:11 → back to Android at 20:17. 300 s)

- Image: `loader-payload-boot_a-full-v54b.bin` (`2c87e69f…`, device repo e15b547). The default is hperf=3.
- The reviewer's verdict is NOT SAFE. Two findings remained, and both were run on the coordinator's judgment.
  - Whether PERF_STATE is initialized after a reset. In v53c run 2, the values were 9/20 even on the boot after Android, so we believe it is initialized.
  - There is no temperature guard. The default is the same setting as v53c.
- How it ended: STOP at 300 s, and it returned to Android via PSCI. No panic.

## Result: passed
- The marker lines (before mapping CSRAM, and before the first access of each domain) both appeared.
- The requested values also matched.
  - dom0: row 9 to row 5 (1700 MHz).
  - dom1: row 20 to row 9 (2400 MHz).
  - The same values after 60 s.
- Restore: written once and read back, and it matched the boot values (9/20).
- Frame interval at unlock: 24 to 30 ms in the stable section. The same level as v53c run 2.

## Next
- Read the temperature: decode the LVTS efuse. Verify the values by comparing with the Android thermal_zone.
- Once the temperature can be read, raise the prime core (hperf=7). Also try values near the maximum.
