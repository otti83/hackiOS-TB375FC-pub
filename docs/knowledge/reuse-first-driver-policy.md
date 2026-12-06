---
name: reuse-first-driver-policy
description: "User rule 2026-11-30: no reinventing drivers — survey existing implementations in a fixed priority order, reuse/port first, get approval before any large own implementation, record provenance per driver"
metadata:
  node_type: memory
  type: feedback
  modified: 2026-11-30T14:53:00.923Z
---

The user's rule, given 2026-11-30: the goal is iPadOS running on the device, not writing our own drivers. Reinventing the wheel is forbidden in principle.

**Before implementing any new feature or driver, survey existing implementations in this order:**
1. UniXNU / HakiOS implementations for the same device (TB375FC);
2. existing implementations for the same SoC (MT6897 / MT8792);
3. XNU/Darwin drivers for other devices;
4. mainline Linux, Android GKI, the MediaTek vendor kernel;
5. U-Boot, EDK II, BSD, Mesa and other OSS.

**Reuse:**
- If a source cannot be used directly, prefer porting, a compatibility layer or a thin adapter. Check license compatibility.
- Separate hardware-specific code from OS-specific code, and do not duplicate generic code.
- Prefer integrating a mature existing implementation over mass-producing low-quality code of our own.

**Approval and records:**
- If a large own implementation seems necessary, present first: the assets surveyed, why they cannot be reused, and the alternatives. Get the user's approval before starting. This overrides the standing autonomy in autonomous-device-runs for that decision.
- Record for every driver: the reuse source, commit, license, porting scope and own-implementation scope, in docs/DRIVER_PROVENANCE.md.

**GPU rule (user, 2026-11-30):** writing our own GPU driver, shader compiler or Metal translation layer is **forbidden**. Reuse the existing UniXNU Mali-G610 CSF work, which runs Metal hardware acceleration on iPadOS 17.7.11:
- UniXNU/UniXNU issue #127;
- Ken-u/Mali, Ken-u/MaliMetal, Ken-u/UniXNU-rk3588-common, Ken-u/UniXNU-evb10.

Port that work to the MT6897's Mali-G615. Only the MT6897-specific power, clock, IOMMU and firmware glue may be ours.

**Why:** the v13–v15 UFS work started writing our own transport and IOKit layer while ShengUfs, billyham07/UniXNU-tb375fc and Hackios existed. The user stopped it, ordered a comparison first, and then made this a standing rule.

**How to apply:** for every new driver or feature, do the survey first, then update DRIVER_PROVENANCE.md. Device-verified probes may stay as diagnostics, but the production driver must come from the reuse plan.
