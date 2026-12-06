# v18 run 1 (R3/R4), unattended (2026-11-30 22:24, boot_a = v18 a8efe987…, run c038425aae50)

**Big step: the iPadOS OS volume from hakios is the kernel's root, and SystemOS is mounted. The run stops at the Data mount.** Returned via PSCI.

**Root**
- Boot device = Mt6897UfsRootWindow / … / DawnUpdate21H461…OS. `BSD root: disk4s1`.
- apfs mountroot mounted the OS volume (UUID 04769D26…, 1,483,776 blocks, unencrypted).
- `Root Volume, root hash authentication is required` → owner-root query → **AUTHENTICATED (UUID only, unverified)**. devfs and mountroot_post_hook follow.

**SystemOS**
- load_init_program → `SystemOS mount enter` → disk3s1 SystemCryptex mounted (8846FE78…) → `SystemOS mount returned`.

**Data**
- `Data mount enter` → `returned`, then **panic: `offline scratch Data mount failed: 2 @kern_exec.c:8198` (ENOENT)**.
- Cause, from earlier in the log: **`Couldn't alloc class "NativeRamBlock"`** (twice). The RamBlock driver class is not in the built kernel, so the Data device never appears. The seed itself was loaded by the FD: `FSOpen scratch-data.img Success`.

**Other notes**
- AppleImage4 nonce-slot reads fail with 2 (no NVRAM). `magazine data cannot be written: 30`.
- AMFI: "Enabling developer mode since protected data is not available".
- No write to UFS happened before the panic. The store was not opened.
