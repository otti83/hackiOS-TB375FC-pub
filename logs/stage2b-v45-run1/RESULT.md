# v45 run 1 result (2026-12-02 16:13 → returned to Android at 16:19. 300 s)

- Image: `loader-payload-boot_a-full-v45.bin` (sha256 `8ef58f00…`)
  - Default is `m8g`.
  - Waiting for touch SPI completion now spaces out the status reads with a 20 µs busy-wait.
  - Reviewer verdict: SIGN-OFF.
- Ending: STOP at 300 s, returned to Android via PSCI. All 8 CPUs online, no panic.

## Result: **fewer timer interrupts and fewer touch errors**
- c4 timer irq: 63,073 (v42 had 3,686,121, v44t had 60,681). c5 was 52,819.
- Touch figures are in the table below.

  | Item | v45 | v44t |
  |---|---|---|
  | reports | 37,063 | 24,766 |
  | spi-err | **500** | 4,935 |
  |  of which recovered | 486 | 3,443 |
  |  of which failed | **7** | 746 |
  | dropped | 853 | 1,615 |

  - All synthetic swipe frames (27) reached HID.
- GPU compositing: 33.5 ms on average from commit to completion (n=59).

## Next
Bring back the faster screen copy (m8f) in a safe form. Move the GPU to one OPP higher.
