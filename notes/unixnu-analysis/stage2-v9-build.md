# Stage 2 v9: the DarwinBoot hand-off fix (FD) + v7's configuration with diagnostics

Host only:
- No device access and no device writes; nothing was pushed.
- The Apple-derived files stay in `UniXNU-Build`, `stage2-out\` and `stage2b-out\`.
- The FD change was approved by the user.
- The loader `99f1bc4` (`a9f7e4cd…`) is unchanged.

## Summary

- **File to write**: `stage2b-out\loader-payload-boot_a-full-v9.bin`
  - SHA-256 `783f12ac70cb304b6f7751cd1b5488947c01484a73ec6119b05d660943c5f876`
- **New FD**: `stage2b-out\SILICIUM_UEFI-v9.fd` `49368a95…` (old: `d25704e2…`)
  - Built from the same source as stage-2b (alpha fix, PSCI reset, SEC HOB); only DarwinBoot's `Entry.S` was changed.
- **The FD diff has been verified.** It was compared per FFS file, with the build paths mapped to each other (`58-compare-fd-modules.py`).
  - **Only DarwinBoot** changed in content (28190 -> 28702 B).
  - The other 43 differ only in the PDB GUID/age (RSDS). 6 are completely identical.
  - The QEMU FD gives the same result.
- **DarwinEnter changes**:
  1. It writes its own code (the part that runs after the MMU is turned off, plus the marker function and string) back to PoC.
  2. It also writes the green-band part back to PoC (the memory is write-through, so this is only to be explicit).
  3. It writes K0a to the pmsg ring just before turning the MMU off and K0b just after.
  4. It performs `ic iallu; dsb; isb` once more right before the branch.
  - Everything the kernel reads with the MMU off (args, ADT, RAM disk, trust cache, kernel) lies within the 256 MiB region, which was already being written back.
  - DarwinEnter uses neither the stack nor page tables after the MMU is turned off.
- **Kernel and payload**:
  - The default entry is "HakiOS v9 (normal)", with the same arguments as v7.
  - B (`hakios-wdt=0`) and C (PSCI reset) remain as the 2nd and 3rd menu entries.
  - **K-entry**: at the kernel's first instruction (`__start`), before touching the band drawing or TOPRGU, "K-entry" is written to the ring.
  - **Screen**: at K3 the tail of the ring is examined, and K0a and K0b are shown in green in the left column. If they are absent, "NOT in the ring" is shown in orange.
- **Response to the reviewer's findings** (details in §4):
  - (1) Marker at the first instruction -> K-entry added.
  - (2) Identity-map check -> verified. UEFI runs with VA=PA, and DarwinEnter, the marker function and the string are all in the same .text. No trampoline is needed.
  - (3) Ring attributes -> 0x480f0000 is UNCACHED, so no write-back is needed.
  - (4) Screen noise is not used as evidence.
  - (5) The test plan is written in §5.
- **Tests**:
  - verify_candidate: 72 PASS / 0 FAIL. A new check was added that the FD hash matches the pinned value. Unpacked size is 42,532,352 B.
  - All QEMU loader cases passed (uefi-payload 6/6, postfail, **android**, fault1 and 2).
  - pmsg order on QEMU (v9 FD): `MU_CHANGE -> K0a -> K0b -> K-entry -> K1 -> K2 -> K3 -> heartbeat` was confirmed. The same order appears in stage-2b's 70-qemu-fd (EL1).
  - Control experiment: with the old FD, K0a and K0b are absent and only K-entry and K1 appear. The kernel also displayed "missing".
  - The WDT procedure test is PASS.
- **Device test** (§5):
  - Film it from the request to the end, and try 10 times in a row.
  - Record the last pmsg marker each time.
  - If all 10 succeed, "nothing was fixed (60% failure rate)" can be strongly rejected. However, proving "failure rate below 5%" needs 59 runs.

## 1. The FD

| | old (stage 2b) | v9 |
| --- | --- | --- |
| device FD | `SILICIUM_UEFI-2b-alpha.fd` `d25704e2edfeef38…` | `SILICIUM_UEFI-v9.fd` `49368a95c17a3230a471a4cd89371a3d309ff253a4753a90b6c196be17135e05` |
| QEMU-GIC FD (test only) | `cabdbcc4…` | `qemu\SILICIUM_UEFI-v9-qemu-gic-TEST-ONLY.fd` `96f47be83139e487…` |

**How it was built** (`stage2b-out\fd\sources\57-build-v9.sh`):
- `/root/stage2b/work-alpha` (and `work-qemu-alpha`) are copied to `work-v9db1` (`work-qemu-v9db1`). The names have the same length, so the paths can be mapped in the comparison.
- `Build/` is dropped, and `stage2-out\device-tb375fc-17\fd-patches\darwinboot\darwinboot-entry-poc.patch` is applied to `tree/drivers/DarwinBoot`.
  - The script checks the file before and after against `Entry.S.orig` and `Entry.S`.
- The same `build` command as `51-setup-build.sh` follows (CLANGPDB DEBUG, same SOURCE_DATE_EPOCH).
- So the alpha display fix, the PSCI SYSTEM_RESET mapping and the SEC entry-argument HOB are carried over unchanged.

**The diff** (`stage2b-out\fd\fd-compare-v9.txt`; `58-compare-fd-modules.py`, new: per FFS file, build paths mapped, RSDS debug records set apart):
- FVMAIN has 50 files:
  - **1 changed: DarwinBoot** (`1b64af87-…`, 28190 → 28702 B);
  - 43 differ only in RSDS GUID/age (a rebuild in a new directory);
  - 6 identical.
- In the SEC part, the only differences are RSDS IDs and the compressed FVMAIN size field.
- The QEMU pair gives the same result.

**Entry.S changes** (`fd-patches\darwinboot\Entry.S`, assembled and disassembled in the built `DarwinBoot.efi`):

| # | Change | Why |
| --- | --- | --- |
| 1 | `dc civac` over `[DarwinEnterStart, DarwinEnterEnd)`: the function, `HakiosMark` and both strings | the code that runs after `msr sctlr_el1` is fetched non-cacheable; DXE loading cleaned it only to PoU |
| 2 | `dc civac` over the green band (`fb`, `size/16`) | explicit; the framebuffer is mapped write-through, so already coherent |
| 3 | `HakiosMark` (the kernel's `hakios_early_mark` algorithm): **K0a** before the MMU-off switch, **K0b** after it | localisation |
| 4 | `ic iallu; dsb sy; isb` right before `br x1` | cheap; nothing stale in the I-cache across the branch |
| — | unchanged | DAIF mask, window clean, `ic iallu`, the SCTLR M/C/I clear, `tlbi vmalle1`, x0 = args |

Everything the kernel reads with the MMU off is inside `[window, window+size)`, which was already cleaned:
- the kernel, args (`ALIGN(kernel end, 16K)`), ADT, RAM disk, trust cache, add-on, policy (DarwinBoot.c:724-731);
- `Used ≤ WindowSize` is checked.

DarwinEnter uses no stack and no page tables after the switch.

## 2. The payload

- **Kernel** (`kernel-v9\kernel.macho` `8d8950ca190d7560…`): v8 (screen log, `wfi=` counter, `k3=`, B/C support) plus generator item 13.
  - At K3 the last 4 KiB of the ring are searched for `K0a DarwinEnter` and `K0b DarwinEnter`.
  - Each is shown as a progress row: green if found, orange `NOT in the ring` if missing.
  - Patch: 10 files, 1369 lines.
- **K-entry crumb** (`device-tb375fc-17\scripts\kentry-crumb.py`, applied to the payload's `Payloads/kernel.macho` after the framework's probe patch):

  | Address | Code |
  | --- | --- |
  | `__start` | `b +4; adr x16, str; adr x17, ret; b _hakios_early_mark; ret: b __start+0x78` (the entry probe) |
  | the zero padding before the probe | the string `[HAKIOS-XNU] K-entry: first kernel instruction (MMU off)` |

  - This is the very first kernel instruction, before the probe reads boot_args, paints the blue band, or K1 touches TOPRGU.
  - x0 is preserved, and everything is PC-relative.
  - It appears in pmsg only (the screen log starts at K5d).
  - Payload kernel `8b1825c83c5e5e37…`.
- **Menu** (`scripts\v9-menu.sh`):
  - 1 `HakiOS v9 (normal)`: default, 5 s; v7's args `… hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150`;
  - 2 `B: hakios-wdt=0 (WDT test)`;
  - 3 `C: PSCI reset at k3=60 s (reset test)`;
  - 4 Restart, 5 Power off.
  - PNG: `stage2-out\qemu\v9-menu\fb-final.png`.
- `payload-v9\payload.img` `0f5aa7cffe2198c2…`; ADT `dc3c549b…`.

## 3. Boot image and tests

| Artifact | SHA-256 |
| --- | --- |
| `stage2b-out\loader-payload-boot_a-full-v9.bin` (**flash this**) | `783f12ac70cb304b6f7751cd1b5488947c01484a73ec6119b05d660943c5f876` |
| `stage2b-out\loader-payload-boot_a-v9.img` | `4806873637e64e939f1e20797e7ad562da9f417318dc917786a9619b2b0b6d0d` |
| `stage2b-out\mtkloader-payload-v9.bin` | `a9f7e4cd…` (unchanged) |

- **verify_candidate.py**: **PASS 72 / FAIL 0** (`verify_candidate-v9.txt`).
  - It is generalised: the FD file is named from its argument.
  - New: `EXPECT_FD_SHA256` pins the FD. `74-candidate-v9.sh` sets it to `49368a95…`, which adds the 72nd check.
  - The inflated kernel field is 42,532,352 B, below 54,231,360 B.
- **QEMU loader payload cases** (`75-qemu-v9.sh`, `UEFI_FD` = the v9 device FD): uefi-payload 6/6, postfail 1/1, **uefi-payload-android (the stock kernel chained)**, fault1, fault2. All pass (`stage2b-out\logs\v9\`).
- **QEMU XNU with the v9 QEMU FD** (`stage2-out\qemu\v9-n-qemugic\`; `71-qemu-xnu.sh` now takes `QFD=`):
  - ring order: `MU_CHANGE 161994` → **K0a → K0b → K-entry → K1 → K2** → `K0a and K0b found in the ring` → **K3** → … → `HAKIOS-INIT` heartbeats.
  - The screen shows the green K0a/K0b rows under the legend (fb-0090s.png). Status `LIVE t=71s … wfi=0 k3=71`.
- **Stage-2b QEMU FD test** (`70-qemu-fd.sh`, now with `QFD=/PL=/TAG=`, `VIRT=off` = EL1 as on the device; `stage2b-out\qemu-fd-virt-off-v9\`):
  - menu, default 'n', DarwinBoot, K0a → K0b → K-entry → K1.
  - With `virtualization=on` (EL2) DarwinBoot returns Unsupported, as designed ("EL1 only").
- **Control**: the same payload under the old QEMU FD (`v9-n-oldfd-qemugic\`): K-entry and K1, **no K0a/K0b**, and the kernel logs `K0a/K0b missing in the ring tail`. So the markers are attributable to the new FD.
- **wdt_sequence_test.py** on the v9 kernel: PASS.

## 4. The reviewer review: what was applied

| Point | Action |
| --- | --- |
| 1. breadcrumb at the very first XNU instruction, before framebuffer/TOPRGU | **Applied**: K-entry at `__start` (§2). A failure can now be placed: before K0a; K0a→K0b (the MMU-off switch); K0b→K-entry (the branch, the first fetch); K-entry→K1 (the entry probe, boot_args, the band); after K1. A separate fixed memory word was not added: the ring is the only record Android can read back, and the crumb sits at a fixed, aligned code address. |
| 2. address continuity / trampoline | **Checked; no trampoline needed.** The FD's MMU tables are identity (`MemoryInitPei.c:136-137`: VirtualBase = PhysicalBase). DarwinEnter, HakiosMark and the strings lie together in DarwinBoot's `.text` (disassembly 0x55cc-0x56cb), so the numeric PC stays valid after the switch. The kernel entry PA is the same as in the successful v7 run (0x4E415488; window allocation is deterministic), so a GenieZone stage-2 permission problem would fail every boot, not intermittently. [V for the identity map and layout; I for GenieZone, since EL2's tables cannot be read from here] |
| 3. ring clean in the marker helper | **Checked; not needed.** 0x480f0000 lies in "PStore", mapped `UNCACHED_UNBUFFERED` by the FD (MemoryMapLib.c:81); after the switch it is device/NC. Both views reach DRAM directly; `HakiosMark` ends with `dsb sy`. The 64-byte padding was kept (harmless); no extra kernel-text I-cache pass was added beyond the single `ic iallu` before the branch. |
| 4. screen noise has low diagnostic value | Agreed; the plan below relies on pmsg markers and video, not on noise. |
| 5. test plan with counting | §5. |

## 5. Practical device test plan

The setup is fixed:
- loader `99f1bc4`, FD `49368a95…`, payload `0f5aa7cf…` (`loader-payload-boot_a-full-v9.bin`);
- the default entry, no keys touched.

For each attempt:
1. Note: the attempt number, cold or warm start (power-off vs reboot before the request), the time.
2. Film the screen from the request to the end. Unplug USB right after the request.
3. Classify the result:
   - **pass** = the heartbeat runs and the red `STOP: observation limit` appears at about 150 s;
   - **fail** = anything else.
4. After every attempt, in Android: save `pmsg-ramoops-0`. Record the **last marker of that boot** from this list:
   `K0a / K0b / K-entry / K1 / K2 / K3 / … / heartbeat / STOP`.
   - The UEFI lines and `MU_CHANGE` come just before K0a.
5. Check expdb's head (it should stay zero).

**Count every attempt. Report each failure by its last confirmed marker.**

**What 10 runs can and cannot show** (before the fix: 3 failures in 5 runs, about 60 %):

| Result | Means |
| --- | --- |
| 10/10 pass | If nothing had changed, the chance of 10 passes would be 0.4¹⁰ ≈ 0.0001, so "unchanged" is rejected. The one-sided 95 % upper bound on the remaining failure rate is still about 26 % (1−0.05^(1/10)). **It does not prove reliability:** a < 5 % rate needs 59 clean runs, < 1 % needs 299. It also does not prove the stale-fetch mechanism, only that the change helped. |
| 5 passes in a row early | Already p ≈ 0.01 against "unchanged". |
| A failure, last marker K0a | The MMU-off switch or the K0b write itself (the fix's target region). |
| A failure, last marker K0b | The branch or the kernel's first fetch, before K-entry. |
| A failure, last marker K-entry | The entry probe (boot_args read, framebuffer band) or K1's TOPRGU writes. |
| A failure, last marker K1 or later | XNU early boot. The screen log then shows more. |

Suggested series: 10 attempts.
- Alternate cold and warm starts.
- Vary the time spent in Android before each request.
- One attempt each with menu entries B and C, once the normal entry has passed at least 5 times.
