# File locations (organized on 2026-12-01)

## This folder (C:\Users\<user>\Desktop\HakiOS)
| Location | Contents |
| --- | --- |
| `docs\` | Policy, procedures, status. [STATUS.md](STATUS.md) (current state), [DRIVER_POLICY.md](DRIVER_POLICY.md), [DRIVER_PROVENANCE.md](DRIVER_PROVENANCE.md), [RECOVERY.md](RECOVERY.md), [PLAN_B_RUNBOOK.md](PLAN_B_RUNBOOK.md), [TEST_RESULTS.md](TEST_RESULTS.md) |
| `notes\` | Investigations, reviews, and per-version build notes. `storage\` (UFS and where things live), `ui\` (display and touch), `gpu\` (Mali), `review-*`, `unixnu-analysis\` |
| `logs\` | Logs from each on-device test. `stage2b-<version>-run<n>\RESULT.md` holds the conclusion |
| `artifacts\images\` | The boot_a images we kept, and [MANIFEST.md](../artifacts/images/MANIFEST.md) |
| `artifacts\fd\` | The current FD (UEFI) |
| `scripts\device\run\` | On-device scripts (write, boot request, log collection, GPT) |
| `stage2-out\` | The current kernel and payload (v23v), `device-tb375fc-17` (a copy of the WSL repository), `saved\` (git bundles), and small build/test scripts for each version |
| `stage2-out\qemu\` | QEMU scripts and helper files (`71-qemu-xnu.sh`, `el2shim.S`/`.bin`, `run-v*.sh`). Kept on C: because they are tools. Large disk images were moved to I: |
| `stage2b-out\` | `verify_candidate.py`, the verify results for each version, the loader itself (`mtkloader-payload-*.bin`), and `fd\sources\` (scripts that build the FD) |
| `stage0-out` ... `stage1d-out` | Artifacts from the early stages (small). Kept as they are |
| `backup\` | Backups of the GPT (primary and backup), misc, metadata, and Magisk (the same files are also on the NAS) |
| `tools-local\` | mtkclient, DA, auth files, preloader, and the stock boot_a for recovery. **Do not delete** |
| `third_party\` | External repositories cloned for comparison (ufs-compare, gpu-compare, ui-compare) and decoded DTs |

## WSL
- **UniXNU-Build** (`C:\Users\<user>\WSL\UniXNU-Build`): the build environment.
  - `/root/stage2/UniXNU`: the framework. Branch `hakios/userdata-partition`.
  - `/root/stage2/xnu-hakios`: the kernel. Branch `hakios/*`.
  - `/root/stage2/device-tb375fc-17`: the device repository (`main`).
  - `/root/stage2b/work-v21db`, `work-qemu-v21db`: working trees for the current FD.
- **Ubuntu-24.04**: the loader repository `~/hakios/xnu-kernel-mtk-helio`.

## NAS
- `I:\hakios-build\`: inputs and outputs used to build the iPadOS image.
  - The IPSW dmg
  - The SHNGROOT image written for hakios (`userdata\userdata-root.img`)
  - The Data seed (`data-seed\`)
- `I:\hakios-archive\20261201\`: items moved out during the cleanup.
  - Old images, kernels, payloads, and QEMU-related files (list in `images-manifest.csv`)
  - The whole WSL build environment as it was before pruning (`UniXNU-Build-full-before-prune.tar`)
- `I:\hakios-archive\20261202\`: more items moved out in the same way (stage2-out, stage2b-out, artifacts-images, logs, etc.).
- `I:\hakios-archive\20261206\`: old builds up to v122h (about 34 GB).
  - `stage2-out\payload-v*`、`stage2-out\kernel-v*`、`stage2b-out\loader-payload-boot_a-full-*.bin`
  - Kept locally: v114p (for returning to the everyday build), v116 (mk template), v121b, v122g, v122h
  - The list is in `items.txt` and the sha256 of each file is in `SHA256SUMS` (the local copies were deleted only after verifying against them following the copy)
- `X:\<share>\lenovo xiaoxin pad pro\`:
  - Scripts and inputs/outputs for the Mac (`hakios-mac\`)
  - GPT backup (`backup-gpt-before-B-20261130\`)
