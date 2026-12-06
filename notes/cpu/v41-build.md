# v41 preparation (ArmCpu `;` fixes A to D, SGI comparison entry m8g, diagnostic consistency)

2026-12-02. Built after the v40 result (result in §6). Not touched on the device. Not pushed.

## 1. Premises
- Second review of v40 (`3bcdf9af…`) (`notes/cpu/v40-reviewer-review2.txt`): asm, ring wait, K-dtr and format are resolved. Only diagnostic consistency remains, and v40 has been run on the device.
- ArmCpu (the board's copy of UniXNU's own code) also still has asm where instructions are dropped because of `;`. Confirmed on the shipped v40 kernel (`patches/asm-audit-diff.py --seq`).
  - signalCPU and ipi_selftest have no MSR ICC_SGI1R_EL1.
  - ArmCpu's functions have no MRS CNTVCT.
  - DAIFSet #3 is also missing.

## 2. ArmCpu fixes (apply the patches one at a time, in this order)
`patches/armcpu/make-armcpu-v41a.py` -> `b` -> `c` -> `d`. Applied in turn to the v36 copy. The diffs are `armcpu-v41a.diff` to `armcpu-v41d.diff`.

| Patch | Contents | Change in behaviour |
|---|---|---|
| **A** (`ArmCpu.cpp:179-191`) | `counter()` becomes an intrinsic (ISB + MRS CNTVCT_EL0). `waitClear` gives up when "the poll count exceeds 100,000 **and** 1 s has passed". With an undefined counter value it was not determined when the give-up would happen. The statement "the 100,000 limit works" in v40-build.md was wrong and has been corrected. | The GICR wake/RWP waits proceed immediately once the bit clears. When it does not clear, they fail only when "the poll count exceeds 100,000 **and** 1 s has passed" (both are required; it does not give up on 1 s alone. Corrected in point 3 of the reviewer's v41 review). The time of the first SGI0 in v35i also becomes correct. |
| **B** (`:129`) | Emit both `mrs daif` and `msr daifset, #3` before the v36 lock (separated by `\n\t`). Restore at the end with `msr daif`. | Interrupts are masked while the lock is held (as intended in v36). |
| **C** (`:736, :835`, selfprobe) | Emit all 3 instructions `dsb ishst; msr icc_sgi1r_el1; isb` in signalCPU and ipi_selftest. Also fix the selfprobe's (`:782-827`) DAIF mask, time read and SGI0R write. At selfprobe `:796` the input `%1` (sgi) and the output `%0` (tb) were swapped, so the value of the tb register was written to ICC_SGI1R_EL1 (the destination was random). Fixed to `msr icc_sgi1r_el1, %1` ... `mrs %0, cntvct_el0`. | **The SGI path really works for the first time.** However, with `armcpu-spi-ipi=1` (the default m8), signalCPU returns to the SPI path before writing the SGI, so m8 does not change. **Correction (point 4 of the reviewer's v41 review):** what `hakios-irqsample=1` calls is `hk_sgi_probe()` in pe_init.c (a different function, fixed in v40), not the ArmCpu `armcpu_sgi_selfprobe()` fixed here. `armcpu_sgi_selfprobe()` is not called from anywhere in the kernel (no call in the v41 kernel). |
| **D** (the remaining 9) | Cases where the first instruction was emitted and only the trailing barrier was dropped: the ISB after writes to ICC_SRE/CNTV_CTL/EOIR/DAIF, the DSB SY and ISB after IGRPEN1, the ISB in `dsb sy; isb`. Fixed with `\n\t` separators. After that, an assert confirms ArmCpu has no asm containing `;`. | Only barriers are added. The ISB after the SRE write now follows the architectural requirement. |

**Verification:** the copy with the 4 patches applied was compiled to an object with the same compile command as the build (`build/armcpu/compile-command.json`, with `-Wno-error` added).

| Instruction | v40 copy | After the 4 patches |
|---|---|---|
| MSR ICC_SGI1R_EL1 | 1 (selfprobe's wrong register) | 3 |
| MRS CNTVCT | 0 | 15 |
| MSR DAIFSet #3 | 0 | 1 |
| MSR ICC_SGI0R_EL1 | 0 | 1 |

(The one `-Werror` error `gController set but not used` also appears with the same command on the v40 copy. It is a difference in reproducing this command and unrelated to the patches.)

## 3. Menu (`scripts/v41-menu.sh`)
- The default stays **`m8`** (SPI IPI). Only the title changed.
- Added **`m8g`**: `m8` with ` armcpu-spi-ipi=1 armcpu-spi-ipi-base=984` removed (951 B). The IPI is sent by SGI (ICC_SGI1R_EL1). This is to compare against m8 the SGI path that really works for the first time with C.
  - Risk: if the SGI does not arrive, there are no IPIs (the same state as v35g). In that case the run ends by itself through the stall check, the 600 s STOP and TOPRGU.
- The other entries are the same as v40.

## 4. Diagnostic consistency (points 3 to 5 and 1 of the second review)
| Point | Response | File |
|---|---|---|
| 3. The idle-side statistics of K-xc were read by the pulse while being updated | A per-core sequence lock; the idle path publishes a snapshot (n, self, jump, last difference, back, most negative value, fwd, minimum lag). The report copies the snapshot before printing, and prints "busy" if it is still inconsistent after 4 tries | `patches/gen41.py` (after gen40) |
| 4. GPU completions with `!request` were not counted | `!request \|\| sequence != hkGpuSeq` are counted together as stale-gpu and ignored | `patches/gopfb/make-gopfb-v41.py` (on top of v40) |
| 5. fbThread read the generation statistics outside the lock | Copy `hkGenNext`, the per-generation counts and `hkWait` inside hkGenLock, release the lock, then compute the averages and print | `patches/v41-display-probe.py` (on top of v40) |
| 1. Audit by instruction sequence | `asm-audit-diff.py --seq`: for each function, checks that the instructions are adjacent in order. Targets are the DAIF save/mask/restore of the SGI probe, the SGI write followed by its ISB and time read, the PMR read with the ISBs around it, the first idle's vct/pct, the ring wait, and ArmCpu's counter/lock/signalCPU/selftest/selfprobe/ISB after SRE. For selfprobe it also checks that the register written to SGI1R and the register that reads CNTVCT are different. On the shipped v40 all v40 items PASS, and all ArmCpu items are "absent" (should become PASS in v41). | `patches/asm-audit-diff.py` |

**What was tried:** in a temporary directory (`/root/stage2/try-v41`), all patches were applied and checked.
- gen41 applied to a copy of v40's make script and generated pe_init.c (+77/-20 lines).
- The 2 display files passed `-fsyntax-only`.
- ArmCpu compiled up to the object (table above).
- A menu run was not tried (a newly built payload is needed).

## 5. Build procedure (after the v40 result arrives)
1. In the WSL repository, apply A -> B -> C -> D in turn to the ArmCpu copy. Apply `make-gopfb-v41.py` to `drivers/GopFramebuffer`. Apply `v41-display-probe.py`.
2. `stage2-out/v41-gen.sh` (adds gen41, into `hakios/v41-smp`).
3. Kernel build (make `v41-kbuild.sh` from v40; log 161) -> payload (`mk-v41.sh`; confirm against v40 that m8g was added and only m8's title changed) -> `113-candidate-v41.sh` -> verify.
4. Run `asm-audit-diff.py --seq KERNEL --expect v41` on the shipped kernel and confirm all PASS.
5. Commit, MANIFEST, review request.

## 6. Build result (2026-12-02)
- Partway through, free space on C: dropped to 0 and the payload write stopped with an I/O error. The ext4 of UniXNU-Build went emergency_ro. The coordinator moved old outputs to `I:\hakios-archive\20261202\` to free C: (6.7 GB) and restarted WSL (journal recovery; git fsck found no problems in either repository). After that, rebuilt from the kernel.
- Commits: device repo **`7da0eaf`** (on top of d15007e). xnu-hakios `hakios/v41-smp` **`a1050ce`** (on top of 34371cb).
- Kernel `8c2dd9b133cf0469323baa50455f9f3340523c5913be231df6c4c190b1efe8a1` (log 161-kernel-v41, rc=0. Same value as the build before the stop). Kernel inside the payload (after kentry-crumb) `9f9a03b6…`.
- payload `75b159d7e664c3221cfc5c82ac02cba8ef50f0822b5f36b14635dd47db0582f1` (2,594,816 B free, log 161d-payload-v41). Menu: v40's 22 entries unchanged except m8's title, m8g = m8 without the SPI IPI (951 B), default m8 (992 B).
- Candidate (`113-candidate-v41.sh`, FD v21, loader `a9f7e4cd…` unchanged):
  - full `d89e2334a00fc7aaa581ca5cdbcff44a6dbfebf284306cc449c927ac56ae4bc3` (`stage2b-out/loader-payload-boot_a-full-v41.bin`)
  - img `c36b8b1120277f1b27f0cd03d4299bc5868668510bded1f450ea2c8679e42e80`
  - verify_candidate **ALL PASSED (72)**, inflated kernel 53,322,416 B (limit 54,231,360)
- `asm-audit-diff.py --seq payload-v41/payload-kernel.macho --expect v41`: **all 16 items PASS** (rc=0).

```
PASS SGI probe: DAIF save + mask                   v40  _hk_pulse+11267
PASS SGI probe: timing before the SGI              v40  _hk_pulse+11330
PASS SGI probe: SGI write then time                v40  _hk_pulse+11334
PASS SGI probe: PMR read between ISBs and times    v40  _hk_pulse+11380
PASS SGI probe: DAIF restore                       v40  _hk_pulse+11284
PASS K-smp first idle: vct + pct                   v40  _hakios_before_wfi+152
PASS ring wait: counter read                       v40  _hakios_prz_putc+44
PASS ArmCpu counter(): ISB + MRS                   v41  __ZN6ArmCpu15initDistributorEv+6, __ZN6ArmCpu17wakeRedistributorEb+43, __ZN6ArmCpu9interruptEv+92
PASS ArmCpu v36 lock: DAIF save + mask             v41  __ZL15spiIpiConfiguremjy+0
PASS ArmCpu signalCPU: SGI write                   v41  __ZN6ArmCpu9signalCPUEP5IOCPU+54
PASS ArmCpu ipi_selftest: SGI write                v41  _armcpu_ipi_selftest+33
PASS ArmCpu selfprobe: DAIF mask                   v41  _armcpu_sgi_selfprobe+1
PASS ArmCpu selfprobe: SGI1R write then time       v41  _armcpu_sgi_selfprobe+49
PASS ArmCpu selfprobe: SGI0R write                 v41  _armcpu_sgi_selfprobe+63
PASS ArmCpu selfprobe: PMR timing                  v41  _armcpu_sgi_selfprobe+83
PASS ArmCpu enableGic: ISB after SRE write         v41  __ZN6ArmCpu9enableGicEv+2
```
