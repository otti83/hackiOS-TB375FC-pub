set -e
cd ~/hakios/xnu-kernel-mtk-helio
bash tests/run.sh > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt 2>&1; echo "tests rc=$?"; tail -1 /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt
grep -E "uefipl_test|^Ran|^OK" /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt
[ -x tools/lint.sh ] && { bash tools/lint.sh 2>&1 | tail -2; } || true
git add loader/chainboot.py loader/mtkloader.c loader/start.S loader/uefipl.h tests/chainboot_test.py tests/run.sh tests/uefipl_test.c
git commit -q -F - <<'MSG'
loader: on the UEFI request, copy a FAT payload to 0x66f00000 and point /chosen initrd at it

chainboot.py --uefi-payload FAT puts a "UEPL" container after the UEFD FD, at the next
4 KiB boundary: {magic, flags (crc32), size, dest 0x66f00000, sha256, crc32, data_off 0x1000},
then the FAT. The program's header word at 0x20 holds its offset (0: none, the FD alone as before).
The inflated blob is refused above 0x7c80000, the output room the TB375FC's LK gives inflate()
(mblock mb_kernel, 0x40000000..0x47c80000).

On a valid UEFI request, boot_uefi() now, before anything is written:
- checks the container (uefipl.h uepl_check: bounds, alignment, size <= 64 MiB, dest, FAT32 boot sector),
- checks the window against pstore, the DTB, marker, scratch, XNU's log, the image and the stub,
- finds LK's /chosen linux,initrd-start/end (4 or 8 bytes each, no resize),
- checks the CRC-32 of the source (CRC32 instructions, after cleaning its lines);
any failure starts Android with the reason on the console and screen. Then it cleans the
window's lines, copies, checks the copy's CRC-32, sets the two cells in place and reads them back;
a failure there (Android's ramdisk is gone) resets with PSCI SYSTEM_RESET instead. Only then does
the stub copy the FD over 0x40000000, as before.

The Android path is unchanged: every function on it compiles to the same code (with -fno-inline,
mtkloader_main too; only boot_uefi differs). tests/uefipl_test.c covers the container checks and the
tree patch on made-up inputs; chainboot_test.py three UEPL cases.

MSG
git log --oneline -3
git show --stat HEAD | tail -10
git diff ff0468c HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-stage2b.diff
git rev-parse HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/commit.txt
git status --short
