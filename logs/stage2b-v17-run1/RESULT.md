# v17 run 1 (R2), unattended (2026-11-30 22:00, boot_a = v17 3fdf046f…; hakios holds the SHNGROOT image fd43ee70… written at R1)

**Result: R2 PASSED.** The boot returned via PSCI (207 s).
- The SHNGROOT manifest in hakios is valid (status 0, GPT 83 entries).
- Window 0 OS: offset 1 MiB, 6,077,580,800 B, published as disk2 (LU2 LBA 18587648).
- Window 1 SystemOS: 3,303,014,400 B, published as disk1 (LBA 20071680).
- **APFS recognizes both windows:**
  - OS: GUID scheme → disk2s1 (APFS type) → container 50F8A67F… → volume **DawnUpdate21H461.J120J121J207J208OS**, disk4s1, **UUID 04769D26-2CA0-4825-B443-E2E5F88300F2**. This is the root UUID.
  - SystemOS: container E886F82C… → volume **DawnUpdate21H461.J120J121J207J208SystemCryptex**, disk3s1.
- APFS notes:
  - `could not retrieve system-volume-auth-blob from device tree`
  - `apfs_extract_root_hash_and_manifest failed (2)`

  This is expected: no iBoot root hash. The owner-root path (R3) handles it.
- "VERIFY FAIL (1)" is misc again: the stale reference, since the wipe zeroed misc. Update the reference to the current misc (all zero).
