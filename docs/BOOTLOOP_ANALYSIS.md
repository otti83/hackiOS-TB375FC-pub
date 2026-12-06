# Bootloop analysis of boot_a with the loader (2026-11-28)

This analysis used reads only; nothing was written to the device. The same material was given to two independent reviewers (their reports are not included here).

## Conclusion

**Control never reached the loader.** LK could not read the vbmeta (signature block) of `boot_a`, so it went on without loading the boot header, hit an ASSERT, halted, and reset. The contents of the loader and XNU are not the cause.

Failure sequence: vbmeta cannot be read -> the step that loads the boot header is skipped -> `g_boot_info.hdr_loaded` stays false -> ASSERT -> HALT -> reset -> loop

## Evidence (confirmed)

### 1. LK log

The LK log is kept in the `expdb` partition. The extract is `tools-local\expdb-fail.txt`. All 5 failed boots show the same sequence:

```
[AVB] img_auth_required = 0
avb_vbmeta_image.c:65: ERROR: Magic is incorrect.
avb_slot_verify.c:778: ERROR: boot_a: Error verifying vbmeta image: invalid vbmeta header
[AVB] avb_ret = 0
[PROFILE] ::: load boot image takes 5013 ms
ASSERT FAILED at (app/mt_boot/boot_info.c:183): g_boot_info.hdr_loaded
HALT: action = 0, reason = 9
```

- `img_auth_required = 0` means authentication is waived (the device is unlocked).
- The failure happened because the marker (`AVB0`) that should be at the start of the vbmeta was not found. Authentication did not reject the image.

### 2. Contents of boot_a on the device

After recovery, I used `dd` over `adb` to read the range that recovery had not overwritten (0x1000000 to 0x1300000) and compared it with the image I had tried to write.
- The range mostly matched, but one 4 KiB page at 0x126c000 was all zeros.
- This page should have held the vbmeta that the footer points to.

### 3. Cause for each of the 2 tests

| Test | What was written | Why the vbmeta could not be read |
|---|---|---|
| 1 | `loader-xnu-boot_a.img` (19.3 MB) | The stock vbmeta is at 0xfac000 (the 16.4 MB position). The image was larger than that and overwrote and destroyed it |
| 2 | `loader-xnu-boot_a-full.bin` with footer | The footer was written, but because of the BROM 7 second limit, the page at 0x126c000 that the footer points to was not written |

### 4. Consistency with the successful case

fbdiag (13.9 MB) booted to Android because it is smaller than the stock vbmeta position and did not destroy the vbmeta. This is consistent with the explanation of the causes above.

## Checks of the image itself

- I confirmed that the image with a footer, built with `avbfooter.py`, is structurally correct (confirmed by both reviewers).
  - The footer points to 0x126c000.
  - The vbmeta there has the same sha256 as the stock one.
- No problem was found in the boot header either.
  - It is v4, page size 4096, ramdisk 0, signature size 0, the same format as stock.
  - The kernel is 19,310,348 bytes, ends before 0x126c000, and does not overlap the vbmeta.

## Not yet confirmed (points to check in the next test)

Even with the vbmeta placed correctly, the hash inside it is still the one for the stock image (length 16,433,152 bytes). We need to check that this does not cause a problem.

| Item | Status | Basis |
|---|---|---|
| Does boot continue when the hash does not match? | It should continue | Verification errors are allowed in the unlocked state (`ALLOW_VERIFICATION_ERROR`). Also confirmed on the device: fbdiag (whose hash differs from stock) booted |
| Is the 19.3 MB kernel loaded to the end? | It should be (not confirmed) | reviewer disassembled LK to check. LK first loads the partition into a 140 MiB buffer, and the kernel is read with the size written in the boot header. No code that truncates to the hash length was found. However, "the whole partition is loaded first" is an inference and is not confirmed |

## Top priority: a "one-time boot" that writes nothing to flash (`fastboot boot`)

This method sends a test image to RAM and boots it once, without writing anything to the flash `boot_a`.
- Even on failure, the next reboot boots from the unmodified stock `boot_a`. That means BROM recovery is no longer needed.
- It satisfies the condition of staying within temporary storage (RAM) only.

What I found:
- LK includes fastboot (`app/fastboot/fastboot.c`).
  - It has `download:`, so an image can be sent to RAM.
  - It also has the string `boot`. However, the string alone cannot confirm whether this is the `fastboot boot` command.
  - fastboot reboots automatically after a period of inactivity (`fastboot mode idle for a while. Trigger system reboot now...`).
- Result of `getvar all`: `unlocked: yes`, `max-download-size: 0x8000000` (128 MiB; the image this time is 64 MiB, so it fits).
- The feature to boot another kernel directly from Android (kexec) is disabled in the kernel (`# CONFIG_KEXEC is not set`). This method cannot be used.
- Slot B has empty lk_b and dtbo_b, so it cannot be used as a fallback on failure.

How to check:
1. Enter fastboot from Android with `adb reboot bootloader`. No button operation is needed.
2. Try to boot the **stock** boot image with `fastboot boot`.
   - If Android boots, `fastboot boot` is usable.
   - If not, only an error is returned and nothing changes.
3. If it works, boot the loader image the same way.
   - Even on failure, a reboot returns to stock Android.
   - The LK log stays in `expdb`.

Only if this method does not work do we go on to plan A below.

**Result (2026-11-28 13:05): not usable.**
- I could enter fastboot with `adb reboot bootloader` and connect from WSL.
- Sending the stock image (`download`) succeeded (16 MB in 50 seconds).
- The boot command returned `FAILED (remote: 'unknown command')`. This LK has no `fastboot boot`.
- `fastboot reboot` returned to stock Android (`verifiedbootstate=orange`). Nothing was written.

## Next candidate: recover through LK fastboot instead of BROM

LK is in `lk_a`, which is not overwritten even if `boot_a` is broken. The log shows that LK checks keys and the boot menu before reading the boot image.

```
detect_key → recovery_check → starting app fastboot → wait_for_enter_fastboot → … → AVB for boot_a
```

- In fact, at 01:50, when `boot_a` was broken, the boot menu (volume up for META MODE, volume down for FASTBOOT) appeared on screen.
- If we can enter fastboot from this menu and have it visible to the PC, recovery needs only `fastboot flash boot_a <stock>`. There is no BROM 7 second limit, and the state is visible on screen.

Unconfirmed points:
- When FASTBOOT was chosen from the menu at 01:50, it did not appear on USB on either Windows or Mac.
- The cause is not yet known. Possibly the confirm key (`MENU_OK_KEY`) had not been pressed.
- First, in a healthy state, enter fastboot from the menu and check whether the PC sees it (no writing).

**Result (2026-11-28 13:2x): I got in, and the PC saw it.**
- Steps:
  1. Reboot with the power button (do not touch volume).
  2. When the Lenovo logo appears, keep volume up pressed.
  3. When the menu appears, select FASTBOOT with volume down.
- It appeared on USB as `0e8d:201c`. After passing it to WSL with usbipd, `fastboot getvar current-slot` returned `a` and `unlocked` returned `yes`.
- Note: if you hold volume up from right after the reboot, you enter BROM instead of the menu (the screen stays dark). Start pressing only after the logo appears.

## Result of plan A (2026-11-28 13:27 to 13:29): success

1. I sent `loader-xnu-boot_a-full.bin` (sha256 `b5d3a86b…54bc3`) with `adb push` and confirmed that the sha256 also matched on the device.
2. I wrote it to `boot_a` with root `dd` (`conv=fsync`).
3. After writing, I ran `sync`, then `blockdev --flushbufs`, dropped the cache, and read back the whole 64 MiB.
   - The sha256 matched: `b5d3a86b…54bc3`.
   - `AVB0` was at 0x126c000.
   - (Side note: `dd iflag=direct` does not work in this device's toybox and gave the hash of empty data, `e3b0c442…`. Do not use it for read-back.)
4. Android booted 46 seconds after `adb reboot`.
   - Kernel: `6.1.78-android14-11`
   - `boot_a` still holds the loader image (sha256 matches).

What this shows:
- LK accepted the relocated vbmeta and the 19.3 MB image.
  - The hash does not match, but it continued booting because of the orange state.
  - The kernel was also loaded without being cut off partway.
- The loader correctly handed control to the Android kernel.
- It is now confirmed that the only cause of the earlier bootloop was the missing vbmeta.

## XNU boot test 1 (2026-11-28 13:31): XNU did not boot, Android booted

- Steps: ran `echo HAKIOS:BOOT-XNU > /dev/pmsg0`, then `adb reboot`. Android booted in 40 seconds.
- The loader log remained in ramoops. The content of `/sys/fs/pstore/console-ramoops-0` was `boot: Android` / `starting Android`.
  - The loader itself runs every time.
  - However, the loader could not find the pmsg marker.
- After the reboot, no pmsg or console log written by the previous Android remained in pstore. On a normal reboot, the DRAM contents of ramoops do not survive.
- What the LK strings and log tell us:
  - LK has `disable DDR_RSV_MODE when lk2 normal reboot` (on a normal reboot, the mode that preserves DRAM contents is turned off) and `eable DDR_RSV_MODE in normal-boot mode`.
  - On an abnormal reset (watchdog or panic), `kedump: read SYS_PSTORE_RAW` saves pstore (0x48090000, 0xe0000) to `expdb`.
  - So DRAM (ramoops) contents likely survive to the next boot **only on an abnormal reset**. They do not survive a normal `reboot`.
- The watchdog that the loader uses when returning from XNU is armed with the DDR_RESERVE bit (0x80), so a path for bringing XNU logs back is consistent with this.
- The way the marker that requests XNU is passed needs to change.
  - Idea: after writing the marker, reboot with a kernel panic (`echo c > /proc/sysrq-trigger`) instead of a normal `reboot`. A panic is an abnormal reset, so the DRAM contents should survive.

## XNU boot test 2 (2026-11-28 13:34, reboot by panic): XNU did not boot, Android booted

- Steps: after writing the marker, I caused a panic with `echo c > /proc/sysrq-trigger`. Android booted in 57 seconds.
- During that time the preloader appeared twice, at 13:34:51 and 13:34:58. That means **there were 2 boots**.
- User observation: red lines and noise appeared on the Lenovo logo, but Android booted normally.
  - The loader draws its own log onto the LK screen. Because the screen orientation differs, the characters are garbled and look like dots and lines (the same as with fbdiag). So I consider these red lines not to be abnormal.
- pstore again contained only the loader log (`boot: Android`).
- LK log in `expdb`:
  - The boot right after the panic was treated as an abnormal boot (`is abnormal boot: 1`, `Not enable DDR_RSV_MODE in abnormal-boot mode`).
  - On the next boot, LK read the pstore saved in `expdb` with `kedump: read SYS_PSTORE_RAW from offset 0x4000 size 0xe0000`.
  - The Android panic log (`Kernel panic - not syncing: sysrq triggered crash`) remained in `expdb`.
  - The marker `HAKIOS:BOOT-XNU` was nowhere in `expdb`.
  - The pstore copy at `expdb` 0x4000 has the `DBGC` header, but its text content was garbled.
- What we know so far: on this device, the ramoops DRAM cannot be carried over to the next boot as is. MTK seems to use a mechanism that saves pstore to `expdb` on an abnormal reset and reads it back on the next boot, but the marker did not survive on that path.
- Unresolved points:
  - How to pass the marker that requests XNU
  - How to bring XNU logs back (after returning from the watchdog, DRAM may not be reliable)

  Both will be redesigned after analyzing how LK's kedump and pstore handling work.

## Next test plans (kept as a record; no longer needed because plan A solved it)

1. **Plan A (preferred): write the current image with footer using root `dd` on Android.**
   - Before rebooting, read back the whole 64 MiB and check the sha256.
   - The signature stays as stock, and we rely only on the behavior of "tolerating a hash mismatch", which has been proven on the device.
   - On failure, restore stock with BROM ([RECOVERY.md](RECOVERY.md), writing takes about 1 second).
   - On failure, the LK log in `expdb` will show the cause.
2. **Plan B (if plan A fails in a way like "the kernel was cut off partway"): use `avbtool add_hash_footer --algorithm NONE` to make a new footer that covers the whole 19.3 MB.**
   - reviewer recommends this one.
   - reviewer recommends postponing it, saying "there is no on-device evidence yet of how LK handles an unsigned vbmeta".
   - So it comes after plan A.

In both plans, to avoid the BROM 7 second limit, the test image is not written through BROM.
