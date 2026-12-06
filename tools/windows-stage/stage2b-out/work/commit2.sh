set -e
cd ~/hakios/xnu-kernel-mtk-helio
bash tests/run.sh > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt 2>&1; echo "tests rc=$?"; tail -1 /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt
bash tools/lint.sh 2>&1 | tail -1
git add loader/chainboot.py loader/mtkloader.c loader/start.S loader/uefipl.h tests/chainboot_test.py tests/uefipl_test.c
git commit -q -F - <<'MSG'
loader: UEFI payload fixes from the pre-test review (nonce first, bounded inputs)

- The nonce is recorded and cleaned to the point of coherency as soon as every check that can still
  start Android has passed, before the first write to the RAM-disk window. A reset after a bad copy or a
  failed /chosen patch now leaves it, so a pstore snapshot LK restores with the request is refused
  (the record, marker + 0x800, lies in the marker page the window is kept clear of). It is written once.
- dtb_size(): LK's tree is bounded by its 4 MiB reservation (mblock mb_dtb 0x47c80000 + 0x400000),
  no longer 64 MiB (uefipl.h upl_dtb_window).
- fdt_initrd_find(): the structure and strings blocks must start after the 40-byte header and must not
  overlap each other (they already had to lie inside totalsize).
- The UEFD lookup moves to uefipl.h uefd_locate(): every bound in subtraction form, no sum can wrap.
- The payload is bounded by the blob's exact length, not the rounded image_size: chainboot.py writes it
  after a "HAKIOS:UEPL-END" marker in the program's data (mtkloader.c uepl_exact); uepl_locate() wants
  the FAT to end exactly there. Data, not a header field: LK never sees it.
- start.S: crc32_range/copy_range16 move after the vectors, behind a .ltorg that keeps the literal
  pool where it was: every symbol of ff0468c's start.S assembles to the same bytes and relocations.
- A test-only hook (UEFI_TEST_BREAK_COPY, never defined by build.sh) damages the copy for the host
  QEMU test of the reset path.

The Android path is unchanged against ff0468c: every function on it, and with -fno-inline
mtkloader_main, compiles to the same code; only boot_uefi and uefi_find differ.
tests/uefipl_test.c: blocks over the header/each other/out of totalsize, the 4 MiB window, UEFD
wrap cases, the exact-length bound; chainboot_test.py: the length slot.

MSG
git log --oneline -3
git diff --stat f0426eb HEAD | tail -1
git diff f0426eb HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-reviewer-fixes.diff
git diff ff0468c HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-stage2b.diff
git rev-parse HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/commit.txt
git status --short
