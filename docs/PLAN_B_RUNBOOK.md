# Plan B: shrink userdata and create a `hakios` partition — runbook for the day (written 2026-11-30)

## 0. Preparation (done)
- **Backup**: `backup\gpt-before-B-20261130\`. The same files are in the NAS at `X:\<share>\lenovo xiaoxin pad pro\backup-gpt-before-B-20261130\`.
  - GPT: primary `gpt-primary.bin` (LBA 0..7, sha256 `5d4b5820…`) and backup `gpt-backup.bin` (LBA 31240184..31240191, `88cb5b96…`)
  - LU0 and LU1, misc, metadata
  - `adb_keys`, /data/adb (tar), the Magisk APK
- **New GPT**: `backup\gpt-B-planned\`. Created by `tools\gpt_plan_b.py`.
  - Primary: `gpt-primary-B.bin` (`a071bfe7…`)
  - Backup: `gpt-backup-B.bin` (`d0262932…`)
  - Changes:
    - Entry #80 `userdata`: change 2803712..31170551 (108.2 GiB) to **2803712..18587391 (60.2 GiB)**.
    - Entry #83 **`hakios`**: create it new as **18587392..31170551 (48.0 GiB)**. The type is Apple APFS (7C3457EF-…).
    - Number of entries: from 82 to 83 (it still fits in the same 3 blocks).
    - The CRCs of the header and the entry array are recomputed.
    - Blocks that change: only LBA 1 and 4 in the primary, and 31240186 and 31240191 in the backup.
  - Other partitions (including mrdump and flashinfo) are not moved.

## 1. Flow on the day (with the user present. Reflects the reviewer's review [GO-with-changes]: `notes/storage/reviewer-review-planB.md`)
| Step | Who | What |
| --- | --- | --- |
| 0 | agent, user | **Dry run of recovery (do not touch the GPT yet)**. Run `adb reboot recovery` and check that the stock recovery screen appears even with the Magisk init_boot. The user selects "Reboot system now" with the volume keys to return to Android. If it does not appear, abort |
| 1 | agent | Read the current GPT in Android (root) and confirm that its sha256 matches the backup. If it does not match, abort |
| 2 | agent | Write **the backup first, the primary after** (`/dev/block/sdc`, 8 blocks of 4096 B each). `sync` -> `echo 3 > drop_caches` -> read back with `iflag=direct` and compare sha256. If it does not match, immediately write the original GPT back |
| 3 | agent | **Immediately `adb reboot recovery`**. This LK does not read the BCB in misc; it enters recovery by the reboot-mode register (confirmed by the reviewer). **Do not put a normal boot between writing the GPT and finishing the wipe.** Do not write to misc |
| 4 | user | In the recovery menu, select "Wipe data/factory reset" to wipe. When it finishes, select "Reboot system now" |
| 5 | user | Go through the initial setup (skipping is fine). Settings -> About tablet -> tap Build number 7 times. Turn on USB debugging in Developer options and "Allow" the connection from the PC |
| 6 | agent, user | `adb install magisk.apk`. At the first `su`, ask the user to press "Allow" on the **Magisk permission screen** shown on the tablet. If Magisk asks for additional setup, ask for that too |
| 7 | agent | Check: `/proc/partitions` has sdc83 (48 GiB). userdata is 60 GiB. Android boots normally. With XNU (v16b), IOMedia count becomes 84 and disk0s83 is `hakios` |

Note: if you stop anywhere in steps 0 to 2, the GPT is still the original or can be returned to it. If it goes wrong from step 3 on, restore with the method in chapter 2.

## 2. How to restore on failure
- **Android does not boot, or LK does not accept the new GPT** (stuck at the logo, drops into fastboot, and so on): **write the original GPT back through BROM.**
  - There are 2 places to write, 64 KiB in total. It fits within the roughly 1 second window available in BROM.
  - If it is restored before the wipe, the contents of userdata are left as they are.

  ```powershell
  $t='C:\Users\<user>\Desktop\HakiOS\tools-local'; $b='C:\Users\<user>\Desktop\HakiOS\backup\gpt-before-B-20261130'; $env:PYTHONUTF8='1'; Set-Location "$t\mtkclient"
  & "$t\mtk-venv\Scripts\python.exe" mtk.py --loader "$t\DA_BR.bin" --auth "$t\da.auth" --preloader "$t\preloader_P98300DA1.bin" multi "wo 0 32768 $b\gpt-primary.bin;wo 127959793664 32768 $b\gpt-backup.bin" 2>&1 | Tee-Object "$t\write-gpt-restore.log"
  ```

  - The button operations to enter BROM are as in chapter B of [RECOVERY.md](RECOVERY.md) (hold power and volume up/down for 20 seconds -> release only power -> keep holding volume up/down for 30 seconds).
  - The `wo` offset is the number of bytes from the start of LU2. It is counted the same way as the proven boot_a write (0x31000000 corresponds to 4 KiB sector 200704).
  - **There is no on-device track record of `wo` to the backup side (an offset beyond 4 GiB).** The preloader does not read the backup if the primary GPT is correct (confirmed by the reviewer). So in BROM, writing only the primary first is enough to boot. The backup can be fixed with dd after returning to Android.
- **Something is wrong after the wipe**: if Android itself boots, write the original GPT back with dd from Android root and wipe again to return to the original layout.

## 3. Notes
- If Android is "wiped" after this work, userdata is recreated at the new size (60 GiB) because of `formattable` and `resize` in the fstab. The `hakios` area is not used by Android.
- OTA uses the COW in userdata. 60 GiB should be enough capacity.
- XNU side: to be able to write to `hakios` (disk0s83), it must be added to the driver's write allow-list (to be done in the next version).
