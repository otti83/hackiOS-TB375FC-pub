set -e
cd ~/hakios/xnu-kernel-mtk-helio
bash tests/run.sh > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt 2>&1; echo "tests rc=$?"; tail -1 /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt
bash tools/lint.sh 2>&1 | tail -1
git add loader/chainboot.py loader/mtkloader.c loader/start.S loader/uefipl.h loader/lzma tests/chainboot_test.py tests/uefipl_test.c
git commit -q -F - <<'MSG'
loader: UEFI payload as an LZMA stream and a trimmed FD, so LK inflates 42.5 MB instead of 110.9 MB

LK inflates the whole kernel field into mb_kernel. With the payload FAT stored as is it was 110.9 MB,
well beyond what this device has inflated (54.2 MB: the XNU image of 2026-11-28). Now:

- chainboot.py --uefi-payload-codec lzma: the FAT as an lzma_alone stream (lc3 lp0 pb2, preset 9e) in the
  UEPL container (flag 2; the header grows to 80 bytes: csize, ccrc32 of the stream padded to 16).
  64 MiB FAT -> 6,465,219 bytes.
- chainboot.py --uefi-trim: the FD without its 0xff fill ("UEFT" {stored, base, full, fill}); the TB375FC FD
  uses 629,248 of its 8 MiB. The loader writes the fill at the FD's base itself, after the payload is placed
  (the point where no way back to Android is left; clear of the loader, its stacks and the FD's bytes, checked).
- The loader (UEFI path only): CRC-32 of the stream; then the caches on with an identity map (as the XNU
  watcher's), LzmaDecode (Igor Pavlov's public-domain decoder, EDK2's copy, loader/lzma) into the board's XNU
  area 0x100000000 as a scratch, the output's CRC-32, the MMU and caches off again (mmu_off: by address, then
  every level by set/way). Only a stream that decodes to exactly the FAT's size, CRC-32 and boot sector goes on;
  any failure starts Android with the RAM-disk window untouched. Then, as before: the nonce, the copy to
  0x66f00000 and its CRC-32, /chosen.
- start.S: mmu_off, after the vectors and the literal pool (nothing before them moves).

The Android path is unchanged against ff0468c (every function on it, mtkloader_main with -fno-inline;
start.S all 18 symbols). Tests: uefipl_test (UEFT, the LZMA header checks), chainboot_test (trim + lzma, an
unknown codec), QEMU: a stream damaged with its CRC made to match falls back to Android before any write to
the window.

MSG
git log --oneline -4
git diff --stat cd05863 HEAD | tail -1
git diff cd05863 HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-v3.diff
git diff ff0468c HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-stage2b.diff
git rev-parse HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/commit.txt
HAKIOS_BOARD=tb375fc bash loader/build.sh > /dev/null 2>&1; echo "rebuilt from $(git rev-parse --short HEAD): $(sha256sum build/loader/mtkloader.bin | cut -c1-64)"
git status --short
cd /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
rm -f work/*.out
find . -type f ! -name SHA256SUMS ! -path './work/*' | sort | xargs sha256sum > SHA256SUMS
wc -l < SHA256SUMS; grep -E "boot_a.*v3|mtkloader-payload-v3" SHA256SUMS
