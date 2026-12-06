# v23u build record: touch stages 2 + 3 (2026-12-01)

Touch is stacked on top of v22b (`e84e821`; the version that set the UFS timeouts to the Linux sd values). The commit is device-tb375fc-17 `1331000`. FD (v21) and loader (v4) are unchanged. It has not yet been tried on the real device. The result of v23t is in [../../logs/stage2b-v23t-run1/RESULT.md](../../logs/stage2b-v23t-run1/RESULT.md) (chip ID is NT36532, the IC firmware is running).

## Stage 2: decoding the reports (`package/Tb375fcTouchDiag.cpp`, `hakios-touch=2` or higher)
- A kernel thread checks GPIO9 every 5 ms. If it is L, there is a report. While a finger is down, it also reads every 100 ms just in case.
- It reads 60 bytes from 0x125800 in 2 parts. This is the same read-only procedure as v23t; the only writes to the IC are the page select and the read address.
- Decoded in Novatek's 10x coordinate format.
  - One slot is 6 bytes, and there are 10 slots. b0 is id<<3|state, and the states used are 1 (touched) and 2 (moved).
  - X is b1:b2 in 0..18399, and Y is b3:b4 in 0..29439.
  - Firmware events such as 0x77 and 0xFE are excluded.
- The log shows the following 3 kinds.
  - `K-touch2: raw …`: the first 40 entries
  - `K-touch2: N finger(s) … -> hid x,y`: when the number of fingers changes. Otherwise, up to 10 per second
  - `K-touch3:`: summary every 10 seconds (reports, IRQs, contacts, frames, HID reports, errors)

## Stage 3: delivering to iOS (`hakios-touch=3 sheng-touch-hid=1`)
- Writes to `native_touch_*` with a seqlock and calls the sink. The form is the same as sirius's `sirius_touch.c`.
- `NativeHidInput.cpp` (ShengHidInput 71a40e76, unmodified) was built in together with the original IOHIDDevice binding.
  - The procedure followed sirius's `build-sheng-hid-input.py`. However, since it is assembled on Linux, the late registration is done by editing the assembly, and clang is used as the assembler.
  - `tests/hid_abi_check.py` confirmed that sirius's record `hid-device-abi.json` matches this kernel's IOHIDDevice.
- `SiriusHidProbe.cpp` (sirius ac0c900) publishes a combined device of keyboard and touch to IOHIDResource. According to sirius's note, this kernel's IOHIDEventDriver has no digitizer personality, so it is made combined.
- **Axis conversion**: the default is `hakios-touch-swap=1`. The touch's long axis (Y) becomes X of the landscape display. The HID units are 30480 for X and 20320 for Y. If the direction is reversed, fix it with `hakios-touch-flipx=1` or `-flipy=1` (added to the boot arguments with EXTRA). Which one to use will be decided from the raw logs on the real device.

## Menu
- The default is `u`. It is `o` (v22b) plus `hakios-touch=3 sheng-touch-hid=1`, with boot arguments of 978 characters and STOP of 600 s.
- `t` (v23t's stage 0 + 1), and `o`, `p`, `i2`, `r`, `w` also remain.

## Deliverables
- Image: `stage2b-out/loader-payload-boot_a-full-v23u.bin` (`2df43c9ee8b41d961ee696f48731ad43d29f37adcb08cf0fd24d227c45942662`)
- Payload: `7f59ba62…`
- Kernel: `d527f59f…`

## Tests
- `tests/nt36532_report_test.py`: ALL PASSED. The decoder and axis conversion were compiled on the host and verified. The idle content seen in v23t (`24 06 1a…`) is decoded as no contact.
- `tests/hid_abi_check.py`: ALL PASSED.
- `tests/mt6897_spi_ipm_test.py`: ALL PASSED.
- `v23u-tests.sh`: PASS 85, FAIL 0. Includes the full set of v22b's UFS tests and the menu checks.
- verify_candidate: ALL PASSED.
- QEMU s0: PSCI reset at +61 s. QEMU has neither SPI2 nor HID, so stages 2 and 3 can be confirmed only on the real device.

## What to look at on the real device
1. `K-touch2: report thread started`, followed by `TOUCH hid keyboard+touch device started on IOHIDResource` and `TOUCH hid event driver … published as the built-in touch screen`.
2. When the screen is touched, `K-touch2: raw` and `K-touch2: 1 finger(s) id … x … y … -> hid …` appear.
3. If hid in `K-touch3:` (`native_touch_hid_reports`) increases, it is reaching iOS.
4. If the touched position and the responding position are offset, decide swap and flip from the raw logs.
