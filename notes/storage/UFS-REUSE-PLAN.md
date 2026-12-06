# UFS driver reuse plan (awaiting approval) 2026-11-30

Basis: [compare-xnu-drivers.md](compare-xnu-drivers.md), [compare-linux-mtk.md](compare-linux-mtk.md). Policy: [../../docs/DRIVER_POLICY.md](../../docs/DRIVER_POLICY.md)

## Assets examined

| Asset | Commit | License | Verdict |
| --- | --- | --- | --- |
| ShengUfs (UniXNU, Qualcomm SM8550) | `02a67a7` | BSD-2-Clause (the files say BSD-2-Clause-Patent) | **Reuse as the generic core.** 32-slot doorbell, completion by interrupt, SCSI response and sense, BUSY retry. Drop the Qualcomm parts and the SMMU |
| billyham07/UniXNU-tb375fc (same device) | `cc4da0e` | BSD-2-Clause-Patent | **Reuse two parts.** (1) The MT6897 PWM to HS-G4 gear switch (`Tb375fcDiag.c:304-356`; the procedure is the same as Linux). (2) The procedure for registering Apple's `IOBlockStorageDevice` from inside the kernel |
| Hackios-mt6833-port | `c24467f` | APSL/MIT | **Do not use.** It is a stub with no content and has no track record on a real device |
| tb375fc-linux (Linux on the same device) | `a887fcc34` | GPL-2.0 | **Reference only.** UFS relies on the state LK leaves, and there is no device-specific fix |
| MT6897 vendor kernel `ufs-mediatek` | `12b6f0b` | GPL-2.0 | **Reference as the authoritative procedure.** Do not copy the code (it is GPL) |
| Apple IOStorageFamily and APFS (already built in) | 21H461 | Apple | **Use as is.** They handle IOMedia, GPT (4 KiB) and BSD nodes |
| Apple's SCSI stack (present in the cache, but not part of the build) | 21H461 | Apple | **Consider later.** It cannot be linked from static kernel code |

## Structure (separate hardware-specific handling from OS-specific handling)

1. **MT6897 platform layer** (our responsibility)
   - The v14 boot procedure (confirmed on the device)
   - Four points to match the vendor procedure
     - Issue the REFCLK SiP notification every time
     - Toggle MTCMOS 0 to 1 at every initialization
     - Host reset (0x112bb048 / 0x112bb04c)
     - The VCCQ low-power block (SiP 0x80)
   - billyham07's HS switch
   - The interrupt is attached with `armcpu_spi_attach(200)`
2. **Generic UFSHCI core**: port ShengUfs's command-related headers. Remove the SMMU and the board-specific policy, and change the interrupt to INTID 200.
3. **IOKit layer**: register the whole of LUN 2 as one `IOBlockStorageDevice`. The registration procedure is billyham07's. Everything above it is left to Apple's standard stack.

## Parts to implement ourselves (things that exist nowhere)

| Part | Reason | Size |
| --- | --- | --- |
| Arrange MT6897 initialization from a state where nothing is running into a proper layer | Both existing ones assume the firmware hands over with HCE=1. On our boot path HCE=0 | Tidying v14 and adding the four points: small |
| The HS switch after our own link establishment, without going through LK | billyham07's handling starts from LK's low-speed state | Small |
| DMA directly into the caller's region (IODMACommand) | Both existing implementations copy through an intermediate buffer | Medium |
| A block device for the whole LUN, and SCSI to IOReturn translation | The existing implementations expose only a window of a fixed range | Medium |
| Asynchronous completion and error recovery (one round of re-initialization) | None of the three recovers after a failure | Medium |
| A list of ranges where LUN 2 writes are allowed | The existing lists are written for other layouts | Small |
| Build settings for xnu-10063 / arm64 | billyham07's procedure targets xnu-12377 / arm64e | Small |

Left out: MCQ (the legacy doorbell is enough), hibern8, encryption, WriteBooster, RPMB.

## Stages and device tests (all return to Android automatically)

| Stage | Content | Pass condition |
| --- | --- | --- |
| S1 | Read-only check (4 items) | MCQCAP, the lane attributes, the device descriptor (manufacturer and spec version), and AHIT can be recorded |
| S2 | Read-only, with the three layers above | 82 IOMedia objects are created. The start of misc matches Android. The interrupt arrives at INTID 200. The link rises to HS-G4 |
| S3 | Writes | Only the allowed regions can be written. The location is decided with the user first, and the work follows |
