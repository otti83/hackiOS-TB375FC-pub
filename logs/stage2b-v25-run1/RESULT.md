# v25 run 1 (2026-12-01 13:57, unattended)

- run `56df5f0ac91f`, boot_a `7f0a2fe2…`. Ended with 600 s → PSCI → Android (14:09).
- Touch: firmware write OK (3368 ms, first attempt). There were 5 SPI transfer retries, and all 5 recovered. The failure seen in v24 is fixed.
- GPU: GPU_ID `b8a31030` was read again (reproducible).
- Sent 2 synthetic swipes. There were 572 errors in the report transfers, of which 566 recovered.
