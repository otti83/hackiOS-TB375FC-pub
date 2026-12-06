set -e
cd ~/hakios/xnu-kernel-mtk-helio
bash tests/run.sh > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt 2>&1; echo "tests rc=$?"; tail -1 /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt
bash tools/lint.sh 2>&1 | tail -1
git add loader/mtkloader.c loader/start.S
git commit -q -F - <<'MSG'
loader: UEFI path: every exception resets, the nonce first, no set/way (v3 review)

- boot_uefi records the request's nonce and makes it durable before anything else of the UEFI path, then
  installs the UEFI path's own exception vectors (start.S uefi_vectors). Every exception from there on (the
  checks, the decode with the MMU on, the RAM-disk window, the FD's fill, the stub) turns the MMU and the
  D-cache off at the current EL with no table used, reports vector/ESR/ELR/FAR and the phase on the fault
  stack inside the program (uefi_fault) and resets with PSCI SYSTEM_RESET: never Android. The next boot is
  Android through the nonce. boot_uefi_run returns only before the window is written and with the MMU off;
  then the loader's own vectors are put back and Android starts as before. loader_fault is unchanged.
- The decode's identity map covers exactly what the decode uses, in 2 MiB blocks: the loader's block (code,
  BSS with the tables and the probabilities, the stacks; __bss_end checked), the stream, the scratch. A CPU
  allocates lines only for addresses it maps cacheable, so by-address clean+invalidate of these ranges before
  mmu_on, before the switch and after it (mmu_off_ranges: M and C off, then dc civac from registers only, the
  TLB and I-cache invalidated) leaves no line of the decode; the set/way sweep is gone. Any other access
  faults, and resets.
- Test-only hooks (UEFI_TEST_FAULT, never defined by build.sh): 1 an access the map does not cover with the
  MMU on, 2 an undefined instruction with half the window written.

The Android path is unchanged against ff0468c: loader_fault, chain_android and every function on it (with
-fno-inline mtkloader_main too); start.S all 18 symbols.

MSG
git log --oneline -3
git diff --stat 63a0b81 HEAD | tail -1
git diff 63a0b81 HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-v4.diff
git diff ff0468c HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/mt6897-uefi-stage2b.diff
git rev-parse HEAD > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/commit.txt
HAKIOS_BOARD=tb375fc bash loader/build.sh > /dev/null 2>&1; echo "rebuilt from $(git rev-parse --short HEAD): $(sha256sum build/loader/mtkloader.bin | cut -c1-64)"
git status --short
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
python3 -I "$D/verify_candidate.py" "$D/loader-payload-boot_a-full-v4.bin" "$D/loader-payload-boot_a-v4.img" \
  /mnt/c/Users/<user>/Desktop/HakiOS/tools-local/boot_a-stock.bin "$D/SILICIUM_UEFI-2b-alpha.fd" "$D/mtkloader-payload-v4.bin" \
  "$D/hakios_platform-tb375fc.h" /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img > "$D/verify_candidate-v4.txt" || true
echo "verify: $(grep -c '^PASS' $D/verify_candidate-v4.txt) PASS, $(tail -1 $D/verify_candidate-v4.txt)"
grep -E '^FAIL|v4:|inflated kernel field' $D/verify_candidate-v4.txt
cd $D
rm -f work/*.out
find . -type f ! -name SHA256SUMS ! -path './work/*' | sort | xargs sha256sum > SHA256SUMS
wc -l < SHA256SUMS; grep -E "boot_a.*v4|mtkloader-payload-v4" SHA256SUMS
