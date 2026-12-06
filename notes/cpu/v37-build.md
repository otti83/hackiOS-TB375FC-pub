# v37 build record (8 cores: A510 E cluster and A715 P cluster)

2026-12-02. The real device was not touched. Nothing was pushed.
**Do not try this on the real device until the reviews (reviewer, then reviewer) are finished.**

## 1. Results so far (v36b-v36d, all 600 s, return via PSCI, no panic)
| Run | Contents | Result |
|---|---|---|
| v36b `m2` | GPU compositing, 2 cores | Plugin lines were kept. st 10-40 ms, ctc 30-60 ms (v34: st 50-1260 ms, ctc 100-400 ms) |
| v36c `s4` | `o`, 4 cores | 4 cores at t=2 s, about 380,000 IPIs, all cores in WFI |
| v36d `m2` (cpus=4) | GPU compositing, 4 cores (all A510) | ctc average 306 ms (v36b 702 ms), animation frame interval about 120 ms, st about 25 ms, ctc about 56 ms, GPU about 30 ms |

## 2. What was investigated (reuse first)
- **XNU constraint**: `ml_parse_cpu_topology` (osfmk/arm64/machine_routines.c), without `HAS_CLUSTER` (BCM2837), decides the cluster number from `cluster_type == P` (E→0, P→1). BCM2837 has `MAX_CPU_CLUSTERS` of 1, and the end of `board_config.h` has `#if MAX_CPU_CLUSTERS == 1 → #undef __ARM_AMP__`. When a P core is present, `cluster_phys_to_logical[1]` is written outside a one-element array on the stack (an assert on DEVELOPMENT, silent corruption on RELEASE).
- **An example running 8 E/P cores on the same OS (iPadOS 17.7.11, xnu-10063)**: alioth (SM8250, A55×4 + A77×4). The UniXNU device record says: "SMP is live on all eight cores and the E/P split reaches the scheduler … the P cluster (c4 to c7) carries several times the E cluster's count, which is the UI workload landing in the P domain". It uses **`native-smp-type-clusters.patch` from FFT-infra/UniXNU-sm8250-common** (`a67a9bf`, BSD-2-Clause-Patent). It is the counterpart of `native-smp-secondary.patch` (which we already use).
  - Contents: (1) On BCM2837, `MAX_CPU_CLUSTERS 2` and `__ARM_AMP__ 1` (placed so that it passes through the later `#undef`). (2) The default of the Edge scheduler when there is no performance controller (CLPC): once all cores are up (`sched_edge_cpu_init_completed`), fixed-priority and timeshare buckets above utility prefer the first P cluster, and utility and background prefer the first E cluster. It is also set on already existing thread groups in the same way as CLPC does, and runnable threads are moved.
  - UniXNU-sheng's `zzyf-sheng-amp.patch` has the same purpose, but it targets SM8550 and exists for both xnu-12377 (iPadOS 26/27) and xnu. The alioth one has a real-device record on xnu-10063, so we chose that one.
- We confirmed that it **applies as is** to our tree (`git apply --check`. Our patches do not touch board_config.h, sched_clutch.c, or thread_group.c).
- **ArmCpu side**: each core's `cluster_type` is taken from the topology, and `ml_processor_register` creates a per-cluster pset (under `__AMP__`, E is pset_node0 and P is pset_node1). When all cores are up it calls `ml_cpu_init_completed()`, but only when `armcpu-edge=1` (the default is 0 because the Edge queues failed the consistency check on iPadOS 27; we are on 17). Without this call, all of Edge's migration and preemption queues stay "not allowed", and threads do not move to the P cluster. → Add `armcpu-edge=1` to `m8` / `s8`.
- **DT / ADT**: cpu4-7 already have `unixnu,cluster-type = "P"`, and the ADT already has 8 `cluster-type` entries. Cache sizes and the like (`l2-cache-size` etc.) are not in the ADT, and XNU treats them as optional and uses 0. We did not add them.
- **IPI**: the SPI IPI is INTID 984 + logical number, so for 8 cores it is 984-991 (the last 8 of this GIC, within range because `base + 8 = 992`). Configuration is already serialized by a lock (v36).
- **perf levels**: a kernel with `__AMP__` exposes `hw.nperflevels` = 2 and `hw.perflevel0/1.*` from the cluster types. UI threads in user space (the render server and so on) are in a high-priority bucket, so the default above prefers the P cluster for them.

## 3. What was changed
| File | Contents |
|---|---|
| `patches/xnu/native-smp-type-clusters.patch` (new, byte-identical to FFT-infra/UniXNU-sm8250-common `a67a9bf`), added to `patches/xnu/series` | §2 above |
| `scripts/v37-menu.sh` (new) | **Default `m8`** = v36b's `m2` with `cpus=2` changed to `cpus=8` and `armcpu-edge=1` added (**992 B**, limit 1000). **`s8`** = the `cpus=8` version of `s4` plus `armcpu-edge=1`. The v36b entries are byte-identical in arguments and title |
| hakios kernel patches, ArmCpu copy, package/ | unchanged (same as v36b) |

**Note**: the patch affects the whole kernel, so the existing `cpus=1` to 4 entries also run on the `__ARM_AMP__` kernel (E cluster only. With no P cores the default preference is not set, and it behaves as before). The alioth record says that a tree without cluster types behaves as "the same single cluster as before", but we have not confirmed behavior with our `cpus=1`.

## 4. Artifacts (§5)


## 6. What to look at in the run (`m8`)
- `K-smp: cpu4..7 step 7`, `all 8 CPUs online`, and the IPI, wfi, and timer counts in the two `smp:` lines (c0-3, c4-7). The `cntvct-cntpct` in `K-smp: core4..7 first idle` (the offset on the A715 side).
- st / ctc, and which cores are busy (if the idle of c4-7 is lower than that of c0-3, the UI is on P).
- STOP and PSCI at 600 s.

## 7. What to check in review
1. Applying `native-smp-type-clusters.patch` to our tree (the Edge default in sched_clutch.c, the added function in thread_group.c).
2. Calling `armcpu-edge=1` (ArmCpu's `ml_cpu_init_completed`) on iPadOS 17.
3. Whether the `cpus=1` / 2 / 4 entries still work as before on the `__ARM_AMP__` kernel.
4. The arguments of `m8` (992 B).

## 5. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v37.bin` (also copied to `artifacts/images/`)  sha256 **`911c9e93fd3bf3f70e3c624b8cb79c8e0eebb48c7d11e75974906e6b272fd98b`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v37.img`  sha256 `06fec6cfc917080e71e8b66d7fd26b27e7ce302e16ea4a1e76f5827dcd6b9f87` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after unpacking **53,301,408 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v37/payload.img`  sha256 `91b2562bb66563ee20ca2b2f5da0124d2620c827c8aba162fda49ceffdae3a62` (free 2,622,976 B, passed the 95 % check). Kernel inside `d34f6ae1…`. `m8` 992 B, `s8` 875 B. The 18 entries of v36b are identical in arguments and title (confirmed with mk-v37.sh) |
| Kernel | `stage2-out/kernel-v37/kernel.macho`  sha256 `26efc4a5543690922cd19100c821d0afc055bccd67e1898d57365c4c37133463`. Confirmed `patch native-smp-type-clusters.patch` in the build log, and `_thread_group_set_default_preferred_clusters` and `_sched_edge_default_preferred_cluster` in the kernel |
| Loader / FD | unchanged |
| Commits | device-tb375fc-17 **`3c032e4`** (the xnu-hakios tree was not changed: the patch is applied by the board's series) |

Scripts: `/root/stage2/v37-kbuild.sh` (`157-kernel-v37.log`, `--local-module driver:ArmCpu`), `stage2-out/payload-v37/mk-v37.sh` (`157d-payload-v37.log`), `stage2b-out/fd/sources/106-candidate-v37.sh` (104 and 105 were used for v36c and v36d). Upstream copy: `/root/stage2/upstream/UniXNU-sm8250-common` (`a67a9bf`).

## Correction (2026-12-02, v40 review round 1, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in an inline asm string every instruction after the first `;` was silently dropped. For example `isb; mrs %0, cntvct_el0` became just an ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**Therefore the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- v37's "core7's CNTVCT is off by about 4,874 s"
- v38's K-tb "CNTVCT−CNTPCT oscillates between about 1 and about 6.86e10" and the heading "CNTPCT ≈ −6.86e10"
- The values of v39's K-xc

`hk_now()` (an intrinsic that emits MRS) and XNU's own time were correct. In v40, all 12 places in the generated pe_init.c that had asm containing `;` were changed to `\n\t`, and MRS was confirmed in the shipped binary.
