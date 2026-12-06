# Results of v89 / v89q (2026-12-03 18:20 to 18:33, m8g page swipe, GPU 820 MHz, 300 s each, STOP → back to Android via PSCI)
- v89: widened the BO cache to 512 MiB and made it also reuse large BOs within 12.5 %. A stall dump and a moving gt window were also included.
- v89q: v89 with logging almost turned off.

  | | fps (161 to 179 s) | Worst interval |
  |---|---|---|
  | v89 | 51.6 | 105 ms |
  | v89q | 51.5 | 103 ms |

  - **Logging is not the cause.**
- K-logcost: the time taken by one 196 B IOLog line.
  - At t=20 s (before the display handover) it is about 11 ms, because it draws to the video console.
  - At t=100 s (iOS running) it is 22 µs on average and 141 µs at most.
  - During boot, one line takes 11 ms because of console drawing. This is a candidate for shortening boot time.
- Stall dumps came out 3 times (no frame arrived for 49 to 50 ms). Analysis was requested.
