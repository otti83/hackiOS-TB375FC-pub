# v17 (R0/R2) build, 2026-11-30

## R0: the SHNGROOT image for `hakios`
- **File:** `I:\hakios-build\userdata\userdata-root.img` (via the symlink out/.../tb375fc/userdata). Report: `stage2-out/rootfs/hakios-root.json`.
- **Size:** 9,382,658,048 B (2,290,688 blocks of 4 KiB).
- **sha256:** image `fd43ee7035ce185ce4215ac93fdc006fd784a54b3b7442e21457c226cbe03093`, manifest `bc908a6c…208d`.
- **OS volume UUID:** `04769D26-2CA0-4825-B443-E2E5F88300F2`, found in the APFS volume superblock of the OS window.

| Region (inside `hakios`) | Byte offset | Size | 4 KiB blocks (relative) | sha256 |
| --- | --- | --- | --- | --- |
| Manifest SHNGROOT v1 | 0 | 1 MiB | 0..255 | bc908a6c… |
| OS (044-76040-038.dmg raw) | 1,048,576 | 6,077,580,800 | 256..1,484,047 | e5634d04… |
| SystemOS (044-76034-038.dmg raw) | 6,079,643,648 | 3,303,014,400 | 1,484,288..2,290,687 | b4908cde… (equals the IPSW pin) |
| (unused) | | | ..8,126,711 | |
| **Data store** (16 GiB seed, R4, data-persist=2) | 33,287,012,352 | 17,179,869,184 | 8,126,712..12,321,015 (LU2 26714104..30908407) | |
| Log reserve (log-reserve=1024 MiB, not used) | | 1 GiB | 12,321,016..12,583,159 | |

**dd plan (Android root):**
1. Write the image to `/dev/block/by-name/hakios` from offset 0, in 4 MiB pieces.
2. Read back and compare with fd43ee70….

Only 9.4 GB is written; the Data store region stays untouched until R4.

## Data seed
- **File:** `I:\hakios-build\data-seed\data-seed.dbr`, sha256 83906bbb… (16 GiB, packed 1,048,704 B, built on the Mac on 2026-11-30). This is installation state: never regenerate it.
- **How it is used:** the payload step takes it, `unixnu build payload --data-ramdisk …/data-seed.dbr`. This needs CONFIG_XNU_OWNER_DATA_MOUNT, NATIVE_RAM_BLOCK and the Data UUID baked in by a kernel build.
- NativeRamBlock serves it with a persistent overlay through `native_ufs_store_open` (16 GiB) and `data-persist=2`. This is R4.

## R2: v17
- `loader-payload-boot_a-full-v17.bin` sha256 `3fdf046f17a349a7abe4c1c49f20465ac0b77be5662396269b2738008d26ade9`. Kernel `ae79edd9…`, payload `9c11ca30…`. The FD and loader are unchanged.
- Default entry r: hakios-ufs=6, meaning v15b read-only plus the SHNGROOT windows. No write window is opened. stop-after is 120.
- Tests: static 49/49, window 28/28, chunk, root (the ShengUfs host tests on our headers plus the real manifest), verify_candidate ALL PASSED, QEMU s0/r PSCI reset at about 60 s.
- Commits:
  - device-tb375fc-17 `b0dc0e1`;
  - UniXNU `hakios/userdata-partition` `79b83ea`;
  - xnu-hakios unchanged (the driver lives in the package archive).
