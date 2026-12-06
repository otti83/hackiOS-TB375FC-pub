# v23w run 1 (2026-12-01 12:29, the user was present and touched the screen)

- Boot request: run `72e81c0e5de6`. Entry `u` was started.
- Ending: 600 s observation limit -> PSCI SYSTEM_RESET -> Android. Android boot completion confirmed at 12:41. The head of expdb is still 0.

## Touch IC firmware (the purpose of v23w)
- FWINFO before the write: check BAD. Garbage left in SRAM by the previous run.
- Write: **OK**. 3212 ms, succeeded on the first attempt. Reset state `a0`, 0 bus errors.
- FWINFO after the write: **check ok**. fw_ver 0x09, x_num 60, y_num 40, abs_x_max 18400, abs_y_max 29440, pid 0x607e.
  - Matches the Android `getevent` values (X 0..18400, Y 0..29440).

## Reports
- Coordinate format: 6-byte slots. b0 = id<<3|status, X = b1:b2, Y = b3:b4 (big-endian), b5 = width. The current decoder reads them correctly.
- Final tally:
  - reports 70855、irq 70861、contacts 6、frames 905、hid 905
  - spi-err 433 (421 of these recovered by retry, 6 failed)
  - status 2 (move): 899 events
- iPadOS side: 905 HID reports arrived. The "Customize" the user saw is what appears when long-pressing the lock screen. So **touch reaches the UI**.

## Axes (result of comparing with the user's actions)
| Action | Raw coordinates tx (X) / ty (Y) |
| --- | --- |
| Top left | 17739 / 770 |
| Top right | 17819 / 28760 |
| Near bottom left | 129 / 560 |
| Swipe from bottom to top (3 times) | X moved from 40-90 to 9319-13219, Y stayed at 14000-14900 |

- On the landscape screen, left/right is the touch Y axis (0 is the left), and up/down is the touch X axis. However up/down is **reversed**: X 0 is the bottom edge.
- With the v23w transform (swap=1, flipy=0), an upward swipe reached HID as a downward swipe. This is why the lock was not released.
- **Fix: flipy=1** (made the default in v23x).

## Remaining problems
- SPI errors at about 0.6 %. Mostly recovered by retry, but there are 6 failures.
