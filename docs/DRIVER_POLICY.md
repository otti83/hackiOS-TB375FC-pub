# Principles for driver development and reuse of existing assets (2026-11-30, user instruction)

The goal of this project is to run iPadOS on real hardware. Writing our own drivers is not a goal in itself. Therefore, re-creating something that already exists is prohibited in principle.

## 1. Order of survey
Before implementing a new feature or driver, survey existing implementations in the following order.

1. UniXNU and HakiOS implementations for the same device (TB375FC)
2. Existing implementations for the same SoC (MT6897, MT8792)
3. XNU and Darwin drivers for other devices
4. Linux mainline, Android GKI, and MediaTek vendor kernels
5. Existing OSS implementations such as U-Boot, EDK II, BSD, and Mesa

## 2. How to proceed with reuse
- Even when something cannot be used as is, prefer reuse through porting, a compatibility layer, or a thin adapter.
- Check that the licenses are compatible.
- Separate hardware-specific code from OS-specific code, and avoid duplicating generic code.
- Prefer integrating a mature existing implementation over adding more immature custom implementations.

## 3. When a large custom implementation is necessary
Before starting, present the following three items and obtain the user's approval.
- The existing assets that were surveyed
- The reasons they cannot be reused
- The alternative proposal

## 4. What to record
For each driver, record the following items in [DRIVER_PROVENANCE.md](DRIVER_PROVENANCE.md).
- Source of reuse
- Commit
- License
- Scope that was ported
- Scope that was implemented independently
