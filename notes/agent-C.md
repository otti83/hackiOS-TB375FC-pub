# Agent C findings — Bootloader unlock, boot chain, recovery (TB375FC / TB373FU, MT6897)

Scope: bootloader unlock (BLU), boot chain, recovery, and how HakiOS-mtk's boot flow maps onto
this device. **No device actions were taken.** Each claim is tagged CONFIRMED (with source) or
UNCONFIRMED. The four distinct security layers are kept separate throughout:

- **Region lock** (CN-vs-global firmware check in LK → "Red State")
- **Bootloader unlock** (`fastboot flashing unlock[_critical]`, seccfg `unlock` bit)
- **AVB / vbmeta** (dm-verity, orange state, rollback index)
- **SoC Secure Boot** (BROM / SBC / DAA / SLA, preloader & LK signature)

> Device target: probably CN **TB375FC** running global ROM
> `TB373FU_ROW_OPEN_USER_M21.814_V_ZUI_17.0.04.021_...`. Bootloader lock state unknown.

---

## 0. Headline / TL;DR

| Question | Answer | Confidence |
|---|---|---|
| Is there an official Lenovo BLU portal for this tablet? | None found. Unlock is a community fastboot method. | UNCONFIRMED (absence of evidence) |
| How does BLU actually work here? | Flash an **unlock-patched LK**, run `fastboot flashing unlock_critical`, then restore stock LK. Stock CN LK refuses `unlock_critical` with an **"SN auth error"**. | CONFIRMED (LosSantosPro release notes relay) |
| Does the repo's `TB375FC_LK_patch.py` do the unlock? | **No.** That script patches a *different* check — the **region check** (Red State). It is NOT the unlock patch. | CONFIRMED (read source) |
| Is MT6897 BROM exploitable (unsigned preloader/LK)? | Very likely **no**. V6-generation, patched BROM, DA auth enforced. mtkclient has only a partial config entry; exploit fields are commented out. | UNCONFIRMED but strongly indicated |
| Is `fastboot boot` (temporary RAM boot) usable as the HakiOS first step? | **No** on two counts: MTK LK generally lacks `fastboot boot`, and the HakiOS loader itself has never worked from RAM — "every run writes `boot_a`". | CONFIRMED (porting.md) + likely (MTK LK) |
| Does the HakiOS loader model fit this device? | Partially. Header **v4 GKI** (kernel-only `boot`, ramdisk in `init_boot`, dtb in `vendor_boot`) vs the loader's assumed **v2** single boot image. Needs adaptation. | CONFIRMED (BoardConfig vs porting.md) |
| Does ramoops (RAM pstore) exist for the log path? | **Unknown and at risk.** Device uses block-backed `pstore` (`init.pstore_blk.sh`), not clearly the RAM ramoops HakiOS needs. | UNCONFIRMED — Phase-0 gate |

---

## 1. Bootloader unlock (BLU)

### 1.1 The two different LK patches — do not conflate

There are **two separate LK modifications** in play, which solve different problems:

| | Repo's `TB375FC_LK_patch.py` | The XDA "unlock" patched LK |
|---|---|---|
| Purpose | Skip the **region check** so a CN unit boots a global ROM without re-regioning ("Red State" fix) | Make **`fastboot flashing unlock_critical`** succeed (stock CN LK returns "SN auth error") |
| Layer | Region lock | Bootloader unlock |
| In this repo? | Yes: `third_party/boot/TB375FC-LK-patch/TB375FC_LK_patch.py` | **No** — referenced only; lives in the XDA thread |
| Source | CONFIRMED (read in full) | CONFIRMED via LosSantosPro release-notes relay; XDA thread itself 403-blocked |

**The repo's LK patch is NOT a bootloader-unlock tool.** Its own README says plainly: *"No bootloader
unlock is needed"* and *"This only makes the bootloader skip its region check."* (CONFIRMED:
`TB375FC-LK-patch/README.md:48,123`).

### 1.2 What the repo's `TB375FC_LK_patch.py` actually patches (CONFIRMED — full read)

File: `third_party/boot/TB375FC-LK-patch/TB375FC_LK_patch.py` (v1.1.0, MIT, stdlib-only).

Logic, byte-for-byte:
- Identifies the stock `lk.img` by **whole-file MD5** against a `KNOWN` table (two entries only):
  - `ZUX 1.5.10.103 (TB375FC, CN)` md5 `d7c52a45…` → patched `9f107694…`
  - `ZUI 17.5.10.084 (TB373FU, global)` md5 `c4a48acd…` → patched `e2f258b2…`
- **Edit 1** at offset `0x1065C`: replaces `ff 03 01 d1` with `c0 03 5f d6`. In AArch64 that is
  `sub sp, sp, #0x7F,...` (function prologue, `0x1d10300ff`) overwritten with **`ret`**
  (`0xd65f03c0`). i.e. it **neuters a function by making it return immediately** — the region-check
  routine. (CONFIRMED by opcode decode; the README calls it the region check.)
- **Edit 2** at `0x103BC0`: splices in a per-stock **data blob** (hex in the table) ahead of 995
  bytes kept from the stock file, repadded from 1008→1088 bytes (adds 80 bytes total). The blobs
  begin `a058060760867693160204032100…` — this looks like an **ASN.1/cert or key structure** (the
  README says the 17.5.10.084 line *"rotate[s] the AVB root key to RSA-4096"*; this blob is the
  substituted region/key data the patched path reads).
- **Edit 3** at `0x1039C0+4`: writes little-endian `1085` as the **logical size** of the new area.
- Writes nothing unless (a) input MD5 is known, (b) the bytes at `0x1065C` match the expected
  prologue, and (c) the **output MD5 matches the stored reference**. Safe-by-construction; refuses
  anything unknown.

**Risks of the repo patch:** writing it to `lk_a`/`lk_b` is a bootloader write — a bad write =
Red State or no-boot (recover via BROM/Download mode, not fastboot). It supports **only** the two
listed builds; the user's `17.0.04.021` is **not** in `KNOWN`, and the README explicitly says
pre-`17.5.10.084` global builds use the **old AVB key** and won't boot behind the new LK. So this
specific tool is **not directly applicable** to the user's current ROM version (UNCONFIRMED whether
a `17.0.04.021`-matching variant exists).

I did **not** run the script (nothing to gain; no device action this round, and no stock `lk.img`
present).

### 1.3 The actual unlock method (CONFIRMED via release-notes relay; XDA thread 403)

From LosSantosPro `android_device_lenovo_TB375FC` release notes (fetched, HTTP 200), the unlock
sequence is:

```
adb reboot bootloader
fastboot flash lk  <patched-unlock-lk>        # SKU-specific; from the XDA unlock thread
fastboot reboot bootloader
fastboot flashing unlock_critical             # confirm on the tablet screen
fastboot flash lk  lk_stock-<SKU>.img         # restore stock LK afterwards
fastboot flash vendor_boot vendor_boot-<SKU>.img
fastboot reboot recovery
```

Key facts:
- Stock CN LK **refuses `fastboot flashing unlock_critical`** → fails with an **"SN auth error"**.
  The patched LK bypasses that serial-number/auth gate. (CONFIRMED relay.)
- The Settings **"OEM unlocking" toggle is described as "optional and does not matter here"** — i.e.
  this is a **fastboot-command unlock via patched LK**, not Lenovo's normal userspace+toggle flow.
  (CONFIRMED relay.) This strongly implies **no working official Lenovo unlock** for this model.
- The **stock LK differs between SKUs** (CN TB375FC vs global TB373FU) and the unlock thread does
  **not** bundle stock LK — you must have your own. Leaving the TB375FC patched/other-SKU LK on a
  TB373FU gives **"Incompatible hardware"** (dtbo mismatch). (CONFIRMED relay.)
- `unlock_critical` (not just `unlock`) is what's used — this unlocks the "critical" partitions
  (bootloader-adjacent). After it, `fastboot flash` of boot/vendor_boot/etc. is allowed.

**CN vs global LK difference:** the stock LK image is per-SKU; the region check and the
RSA-4096 AVB key rotation landed on the `17.5.10.084`/`1.5.10.103` generation. A CN unit's LK
enforces the CN region; a global ROM trips it → Red State unless region-patched. (CONFIRMED:
`TB375FC-LK-patch/README.md`.) The unlock gate (SN auth) appears on the CN LK specifically.

**Effect of a global ROM on a CN unit:**
- **Region lock:** a global system behind the stock CN LK → **Red State** (fail-to-boot screen,
  self-reboot loop). (CONFIRMED README.)
- **Anti-rollback:** the newer generation carries a rotated AVB root key; older global builds
  (`17.0.04.266`, `17.5.10.020/.043/.057`) are signed with the **old** key and won't boot behind
  the new LK (a key/rollback-style rejection). (CONFIRMED README.) Note the user's ROM is
  `17.0.04.021` — an **old-key** generation — so whether it's running on an old or new LK matters
  and is UNCONFIRMED.

### 1.4 Applicability to the user's ROM `ZUI 17.0.04.021`

- The repo region-patch tool does **not** list `17.0.04.021`; it targets `17.5.10.084`/`1.5.10.103`.
  **Not directly usable** on `17.0.04.021`. (CONFIRMED by `KNOWN` table.)
- The unlock method (patched LK + `unlock_critical`) is version-independent in principle, but the
  **matching stock + patched LK for the `17.0.04.021`/`M21.814` build is UNCONFIRMED** to exist.
- Whether `17.0.04.021` is even a Red-State situation depends on the installed LK's region, which is
  unknown. UNCONFIRMED.

### 1.5 Data wipe on BLU

UNCONFIRMED from sources read. Android norm is that `flashing unlock` wipes `/data` (and resets FRP).
Because this path flashes LK and runs `unlock_critical`, **assume a full `/data` wipe** and back up
first. (UNCONFIRMED — treat as "wipes".)

---

## 2. Boot chain, A/B, AVB, Secure Boot

### 2.1 Partition / header layout (CONFIRMED — BoardConfig + twrp.flags)

- **Boot image header: v4**, GKI. `BOARD_BOOT_HEADER_VERSION=4`, `BOARD_INIT_BOOT_HEADER_VERSION=4`,
  `BOARD_VENDOR_BOOT_HEADER_VERSION=4`, `BOARD_USES_GENERIC_KERNEL_IMAGE=true`.
  (`TB375FC/BoardConfig.mk:50-52,81`)
- Role split (GKI v4):
  - **`boot`** = GKI **kernel only** (`Image.gz`, ~34 MB ARM64). No ramdisk, no dtb inside.
  - **`init_boot`** = the **generic ramdisk** (first-stage init). 8 MB partition.
  - **`vendor_boot`** = **dtb** (411,876-byte dtb from stock) + vendor ramdisk + **recovery ramdisk
    fragment**. 64 MB. Recovery is a `vendor_ramdisk01` fragment selected by the `misc` BCB, not a
    separate `recovery` partition. (`BoardConfig.mk:272-278`)
  - **`dtbo`** = device-tree overlays, separate partition, **AVB-verified even with verity off**
    (see 2.3). 8 MB.
- **A/B: Virtual A/B with compression (snapuserd).** `BOARD_VIRTUAL_AB_ENABLE=true`,
  `AB_OTA_UPDATER=true`. Slotted partitions include boot/vendor_boot/init_boot/dtbo/vbmeta*/lk/tee
  and the super sub-partitions. (`BoardConfig.mk:88-90,143-160`; twrp.flags shows `slotselect` on
  `lk`, `tee`, `scp`, etc.)
- **Super** (dynamic): system, system_ext, product, vendor, odm, *_dlkm — all **EROFS**;
  `/data` + `/metadata` **F2FS**. (`BoardConfig.mk:189-205`)
- **Storage is UFS**, not eMMC (fstab "emmc" tokens are TWRP fs-type labels). (README:
  "128/256 GB UFS".)

### 2.2 Known A/B issue — the broken `_b` slot (CONFIRMED relay)

LosSantosPro notes: **Lenovo ships a broken `_b` slot**; a virgin device must first sideload
`copy-partitions-lenovo-mt6897-signed.zip` once (to mirror partitions into slot B) before a normal
A/B ROM install. (CONFIRMED relay.) This matters for HakiOS, which assumes slot A is active and
never touches B (and `xnu-cycle.sh` **refuses unless `current-slot == a`**).

### 2.3 AVB / vbmeta posture (CONFIRMED — BoardConfig comments, very detailed)

The device tree documents MTK-specific AVB behavior (`BoardConfig.mk:213-270`):
- Top-level `vbmeta` built with **`--flags 3`** = HASHTREE_DISABLED | VERIFICATION_DISABLED → **dm-
  verity off device-wide** on an unlocked bootloader (standard LineageOS A/B posture).
- **This MTK LK/preloader is stricter than stock libavb** in three documented ways:
  1. It **reads the chained `vbmeta_system`/`vbmeta_vendor` directly** and enforces them, so those
     must **also** carry `--flags 3`, else it rejects boot as **"incompatible hardware"** (the same
     class of failure as flashing ROW on CN).
  2. It **enforces AVB anti-rollback even with VERIFICATION_DISABLED**: a non-zero rollback index is
     rejected. `BOARD_AVB_ROLLBACK_INDEX := 0` is mandatory here (SPL-timestamp rollback indices used
     by some Qualcomm LOS trees brick this LK).
  3. It **validates the `dtbo` AVB hash descriptor** against the vbmeta copy even with verity off,
     rejecting a salt/hash mismatch as "incompatible hardware" → the per-SKU dtbo + **pinned OEM
     salt** requirement (`--salt …`), different for TB375FC vs TB373FU.
- **Verified-boot state after unlock: ORANGE.** The TEE reports orange/unlocked faithfully; Play
  Integrity drops to `MEETS_BASIC_INTEGRITY` only. (CONFIRMED: `GAPPS.md:24-26`.)
- `ro.oem_unlock_supported=1` in stock vendor props (`tb375fc-stock-vendor-props.mk:117`) —
  the OEM-unlock capability flag is present. (CONFIRMED.)

**Implication for HakiOS:** to flash a modified `boot` and boot it, you want vbmeta with verity +
verification disabled (orange/unlocked), **rollback index 0**, and the **correct per-SKU dtbo left
intact**. Do not alter dtbo. HakiOS writing only `boot_a` leaves dtbo/vbmeta as-is, which is the
safe posture here.

### 2.4 MT6897 Secure Boot / BROM constraints (strongly indicated; some UNCONFIRMED)

- **mtkclient** has an MT6897 entry: `brom_config.py` key `0x1203`, name `"MT6897"`,
  `"Dimensity 8300 Ultra"`, `damode=DAmodes.XML` (V6/XML DA). **But most BROM-exploit fields
  (cqdma_base, ap_dma_mem, blacklist, send_ptr, cmd_handler…) are commented out**, and
  `loader=mt6897_payload.bin` is commented out. (CONFIRMED relay from mtkclient source.)
- This SoC is the **V6 / patched-BROM generation**. mtkclient's README says for that generation:
  *"the bootrom is patched. You need to use the --loader option … Bootrom won't work, you need to use
  preloader mode."* MT6897 isn't in the README's explicit V6 list, but its config and chip family
  place it there. (CONFIRMED relay.)
- **DA authentication is enforced on Lenovo MT6897**: the pixelos-port flashing recipe names
  **`DA_BR.bin` and `da.auth`** as required files that "come from your own stock firmware."
  (CONFIRMED: `tb375fc-pixelos-port/README.md:72-74`.) This means SP Flash Tool / mtkclient need the
  **signed DA + auth file** — i.e. **SLA/DAA/SBC are active**.
- **Conclusion:** you **cannot flash an unsigned preloader or LK via BROM** on this device; BROM is
  not readily exploitable (no public kamakiri/hashimoto for this gen in mtkclient as of sources
  read). The practical consequences:
  - Preloader and LK must stay **stock-signed** (the unlock uses a *signed* Lenovo LK that was
    byte-patched — it still passes because… UNCONFIRMED exactly how; the region-patch README claims
    its output "passed the same checks the tablet applies to a bootloader image" offline, which
    implies **LK is NOT individually signature-checked by the preloader on this device**, or the
    check is the one being patched out). **This is the single most important UNCONFIRMED point for
    the unlock path** — see §5.
  - **The only realistic HakiOS entry point is the `boot` image kernel** (what the loader already
    targets), not preloader/LK replacement.

### 2.5 Fastboot (LK) vs fastbootd; `fastboot boot`

- **LK fastboot** exists (the unlock commands run there). **fastbootd** (userspace) is confirmed
  working in the OrangeFox/TWRP tree feature list. (CONFIRMED: OrangeFox README "Fastbootd [X]".)
- **`fastboot boot <img>` (temporary RAM boot): almost certainly NOT supported.** MTK LK
  historically omits the `boot` (download-and-boot-from-RAM) command. No source read shows it being
  used; all flows use `fastboot flash`. (UNCONFIRMED directly, but strongly indicated — treat as
  unsupported.) Independently, **the HakiOS loader has never worked from RAM**: porting.md states
  *"A boot from RAM alone (`fastboot boot` …) has not been made to work with this loader: every run
  writes `boot_a`."* So even if LK supported it, HakiOS wouldn't use it today.

---

## 3. Stock ROM recovery (firmware sources, tools, risk, backup)

### 3.1 Where to get full firmware

- **TB375FC (CN):** Lenovo ZUI/ZUX official channel or community mirrors; the region-patch README
  and pixelos-port both assume the user supplies the **official package** (scatter + images +
  `DA_BR.bin` + `da.auth` + `SPFlashToolV6.exe`). No single canonical URL confirmed. UNCONFIRMED
  (exact mirror).
- **TB373FU (global):** **Lenovo Rescue and Smart Assistant (LMSA)** is the normal route to pull
  the signed ROW firmware (LMSA "Rescue"/"Software Fix" downloads the full package for a connected
  or model-specified device). UNCONFIRMED that LMSA lists TB373FU specifically, but it is the
  standard Lenovo/Motorola path. The **Moto Pad 60 Pro (XT2571-1)** is the same tablet/firmware and
  may be an alternate firmware source. (CONFIRMED same-hardware: TB373FU README.)
- The global package reportedly ships the **scatter encrypted** (`MT6897_Android_scatter.t/.x`) from
  the `17.5.10.084` line; a decrypted scatter for your storage size must be placed at
  `image/MT6897_Android_scatter.xml`. (CONFIRMED: `TB375FC-LK-patch/README.md:86-90`.)

### 3.2 Tools

| Tool | Use | Caveat |
|---|---|---|
| **SP Flash Tool V6** (`SPFlashToolV6.exe`, ships in package) | Download Only / Download mode writes to UFS partitions | Needs **decrypted scatter**, **`DA_BR.bin`**, **`da.auth`** for MT6897 (DA auth enforced). Use the scatter at `image/download_agent/flash.xml`, **not** the root `flash.xml` (wrong chip). |
| **LMSA / Rescue** | Pull + flash full stock ROW firmware; recover bricks | Easiest full-restore for TB373FU. |
| **mtkclient** | Partition read/write in Preloader mode; `da seccfg` | MT6897 config is **partial**; BROM exploit not available; needs signed loader/auth. Good for **backups** and for writing `lk_a`/`lk_b` when fastboot is gone. |
| **fastboot (LK) / fastbootd** | Flash boot/vendor_boot/init_boot/dtbo/super once **unlocked** | `fastboot flash` refused while **locked**. |

### 3.3 What is risky (do NOT casually write)

- **`preloader_a/_b`** — a failed/interrupted preloader write drops you from Preloader download mode
  to **BootROM-only** recovery, which here needs signed DA+auth. The region-patch README says **CN
  and global preloaders are the same program** → no reason to write it; **always deselect it** in
  SP Flash Tool. (CONFIRMED README:102-106.)
- **`lk` / `lk_a` / `lk_b`** — bootloader; a bad write = Red State / no-boot.
- **`seccfg`** — holds the lock state; corrupting it can brick or lock you out.
- **`Rescue.cmd` / "Firmware Upgrade" mode** — the region-patch README: *"Never run `Rescue.cmd` …
  On a Chinese unit that touches the preloader and the partition table and leaves the tablet
  unbootable."* (CONFIRMED README:111-113.)
- **`userdata`** — flashing it wipes everything; deselect to keep data. (CONFIRMED README:107.)

### 3.4 Recommended read-only backup list (before ANY write)

Back these up (readback via mtkclient `r <part> <file>` in Preloader mode, or TWRP backup — both are
reads, no writes). All are confirmed present on-device (twrp.flags, fstab):

`boot_a`, `boot_b`, `init_boot_a/_b`, `vendor_boot_a/_b`, `dtbo_a/_b`, `vbmeta_a/_b`,
`vbmeta_system_a/_b`, `vbmeta_vendor_a/_b`, **`lk_a`, `lk_b`** (per-SKU — essential for Red-State/
unlock recovery), **`seccfg`**, **`proinfo`**, **`nvram`**, **`nvdata`**, **`nvcfg`**,
**`protect1`/`protect2`** (`protect_f`/`protect_s`), **`persist`**, `misc`, `frp`, `expdb`,
`preloader_a/_b` (read-only copy for reference), `md1img`, `tee_a/_b`, `logo`.
The region-patch README stresses: *"Make a full readback of your own partitions before you start —
an official package is not a substitute for your device's own data (`proinfo`, `nvram`, `persist`,
`seccfg`)."* (CONFIRMED README:179.)

**Backing up without writing:** mtkclient reads (`mtk r <partition> out.bin`) and TWRP/OrangeFox
"Backup" are non-destructive. Avoid anything labelled format/erase/Firmware-Upgrade. Entering
Preloader (BROM) download mode and *reading* writes nothing.

---

## 4. HakiOS-mtk boot flow vs this device

HakiOS-mtk model (porting.md): LK loads `boot_a`; its "kernel" is `mtkloader.bin | pad to 0x40000 |
Android's own Image | XNU payload`, gzip-wrapped. Default boots Android; XNU starts only when the
loader finds `HAKIOS:BOOT-XNU` in the **ramoops pmsg zone** (written by `tools/boot-xnu.sh`); after
an XNU run it warm-resets back to Android and the log is recovered from **ramoops** at
`/sys/fs/pstore/console-ramoops-0` (+ `pmsg-ramoops-0`). Requirements: unlocked BL + `fastboot flash
boot_a`, **root** under Android, **ramoops** in the kernel, a **BROM way-back**, and a **system
partition**.

### 4.1 Compatibility matrix

| HakiOS requirement | This device | Status |
|---|---|---|
| Unlocked bootloader + `fastboot flash boot_a` | Unlock = patched-LK + `unlock_critical` (§1.3); fastboot flash works once unlocked | CONFIRMED method; **unlock not yet done on user's unit** |
| Loads `boot` as **v2** single image w/ Android Image inside | Device is **v4 GKI**: `boot` = kernel-only; ramdisk in `init_boot`, dtb in `vendor_boot` | **MISMATCH — loader packer assumes v2.** `chainboot.py` prepends mtkloader to the kernel; here that kernel slot IS the GKI `Image.gz`, which is workable, but there is **no ramdisk/dtb in `boot` to preserve** (porting.md says it keeps "Android's ramdisk, dtb and command line"). LK supplies ramdisk/dtb from init_boot/vendor_boot. **Needs validation / loader adaptation.** |
| **Root** under Android (su) for pmsg flag, dd, log read | LineageOS/PixelOS builds exist; root via **Magisk patch of `init_boot`** (GKI → ramdisk is in init_boot, not boot) | CONFIRMED path (GAPPS.md patches init_boot). HakiOS's `backup/boot_a_magisk.img` note assumes root ramdisk in **boot**; here it's **init_boot** — adjust. |
| **ramoops** (RAM pstore): `console-ramoops-0` survives warm reset | Device uses **block-backed pstore** (`init.pstore_blk.sh`, `pstore` block device in sepolicy); **no ramoops reserved-memory node found** in fstab, and dtb strings didn't surface one | **UNCONFIRMED — HIGH RISK.** If only block-pstore exists (flushed to a flash `pstore` partition on reboot) and there is **no RAM ramoops that survives a warm reset**, HakiOS's log path and `HAKIOS:BOOT-XNU` pmsg flag mechanism **do not work as-is**. Must verify on device (Phase 0). |
| A **way back** not needing the written partition | A/B: recovery+fastbootd live in `vendor_boot`/`boot`; a `boot_a` that hangs before LK keys → still have fastboot *if* LK runs; ultimate fallback is **BROM Download mode** | BROM reachable but **needs signed DA+auth** (§2.4) → way-back is **weaker** than the MT6768 first phone. Verify BROM + keep stock `boot_a`/`lk` images ready. **Slot B is never written** (good; but note Lenovo's broken `_b`). |
| **System partition** for the XNU root (`xnusys`, ~4 GiB) | No spare partition; would be **carved from `userdata`** (porting.md's method), rewriting the GPT — the step that can lose userdata. UFS here. | CONFIRMED approach; **risky GPT rewrite**, UFS not eMMC (HakiOS `msdc.h`/eMMC driver assumes MSDC — **UFS needs a new storage driver**, per porting.md "UFS phone … a driver you write"). |
| `fastboot boot` as a safer first step (no flash) | Not supported by MTK LK (likely) **and** not supported by the loader | **No.** The safer first step is still `fastboot flash boot_a` of a **known-good rooted image** with a BROM fallback prepared, exactly as `xnu-cycle.sh` does. |

### 4.2 Is `fastboot boot` a safer first step? — No

Both the device (MTK LK lacks the command, UNCONFIRMED-but-likely) and the loader (never made to
work from RAM, CONFIRMED porting.md) rule it out. The least-risky first step is: unlock, prepare a
BROM download-mode rescue (verify it connects and keep stock `boot_a`+`lk_a`+`lk_b` readbacks), then
`fastboot flash boot_a` a **Magisk-rooted stock boot** and confirm root + **confirm ramoops exists**
*before* introducing the loader.

### 4.3 Extra porting gaps specific to MT6897/this tablet (not in the MT6768 playbook)

- **UFS, not eMMC** → HakiOS `msdc.h` storage path is wrong; a UFS driver is required (porting.md
  flags this generically).
- **v4 GKI three-image split** → loader/packer assumptions about a single boot image need revisiting.
- **dtbo AVB enforcement + per-SKU salt** → never modify dtbo; keep the SKU-correct one.
- **DA-auth-locked BROM** → the "mtkclient rescue" the first phone relied on needs the signed
  `DA_BR.bin` + `da.auth` for *this* device in hand **before** the first flash.

---

## 5. Explicit UNCONFIRMED list

1. **Exact unlock mechanism of the patched LK** — *how* a byte-patched (unsigned-delta) Lenovo LK
   still boots: is LK not individually signature-verified by the preloader on this device, or is the
   signature check the very thing being patched? Load-bearing for both unlock and any HakiOS LK
   interaction. (The region-patch tool implies LK is accepted after patching, but the mechanism is
   unverified.)
2. **Whether an official Lenovo BLU exists** for TB375FC/TB373FU (none found; community method only).
3. **Data wipe on `unlock_critical`** — assumed yes, not verified.
4. **Applicability to ROM `17.0.04.021`** — the repo region-patch tool does not cover it; matching
   stock/unlock LK for `M21.814 / 17.0.04.021` unverified. Also unknown whether the user's unit is in
   Red State at all (depends on installed LK region).
5. **ramoops (RAM pstore) presence** — whether `/sys/fs/pstore/console-ramoops-0` /
   `pmsg-ramoops-0` exist and survive a warm reset, vs block-only pstore. **Phase-0 gate for HakiOS.**
6. **MT6897 BROM exploitability** — no public exploit in mtkclient sources read; DA auth enforced.
   Treated as "preloader/LK cannot be replaced unsigned," but not positively proven closed.
7. **`fastboot boot` support in this LK** — believed absent, not directly tested in any source.
8. **Current bootloader lock state of the user's unit** — unknown.
9. **Whether the user's unit is CN TB375FC and whether it currently runs the global `17.0.04.021`**
   as assumed.
10. **Exact official firmware download URLs / LMSA coverage** for TB373FU/TB375FC.
11. **XDA unlock thread content** — the primary source (`xdaforums.com/t/…4717695/`) returned **HTTP
    403** to automated fetch; all XDA claims here are **relayed via the LosSantosPro release notes**,
    not read first-hand. Recommend the user open the thread in a browser.

---

## 6. Phase-0 read-only device checks for the user (no writes)

Run under Android (adb), in fastboot, and optionally in BROM/Preloader — **all read-only**. Each line
says what it tells us.

### Under Android (`adb shell`, some need root)
| Command | Tells us |
|---|---|
| `getprop ro.boot.verifiedbootstate` | AVB state: `green`=locked/verified, `orange`=unlocked, `yellow`/`red`. Confirms lock/unlock + verity posture. |
| `getprop ro.boot.flash.locked` | `0`=unlocked, `1`=locked (bootloader). |
| `getprop ro.boot.vbmeta.device_state` | `locked`/`unlocked` as the bootloader reported it. |
| `getprop ro.oem_unlock_supported` | Whether OEM-unlock capability is advertised (expect `1`). |
| `getprop ro.boot.verifiedbootstate; getprop ro.boot.veritymode` | verity enforcing vs disabled. |
| `getprop ro.product.device` / `ro.build.product` / `ro.build.fingerprint` | Confirms CN TB375FC vs global TB373FU and exact ROM (`17.0.04.021`). |
| `getprop ro.boot.slot_suffix` / `bootctl get-current-slot` | Current A/B slot (HakiOS needs `a`). |
| `getprop ro.boot.hwc` / `ro.boot.hwver` / region props | Region identity (Red-State relevance). |
| `su -c 'ls -l /sys/fs/pstore/'` | **Key:** does `console-ramoops-0` / `pmsg-ramoops-0` exist? (RAM ramoops present?) |
| `su -c 'cat /proc/cmdline'` | Look for `ramoops`, `pstore`, `console=`; confirms whether ramoops is wired via cmdline. |
| `su -c 'cat /sys/firmware/devicetree/base/reserved-memory/*/compatible' 2>/dev/null \| tr "\0" " "` | Shows a `ramoops`/`pstore` reserved-memory node if present (addresses for the board file). |
| `su -c 'cat /proc/iomem \| grep -iE "ramoops\|pstore\|Kernel code"'` | Kernel load address + ramoops region (board-file values). |
| `su -c 'cat /proc/dumchar_info' 2>/dev/null` or `ls -l /dev/block/by-name/` | Full partition map incl. a dedicated `pstore` partition (block-pstore confirmation) and `lk_a/_b`, `seccfg`, `proinfo`. |
| `su -c 'dd if=/dev/block/by-name/... '` (readback to file) | **Backups** — read only; never `of=` a device. |

### In fastboot (`fastboot …`) — read-only getvars
| Command | Tells us |
|---|---|
| `fastboot getvar all` | Dumps unlock state, current-slot, partition sizes, secure flag, etc. The single most useful check. |
| `fastboot getvar unlocked` | `yes`/`no` bootloader unlock state. |
| `fastboot getvar current-slot` | Active slot (expect `a`). |
| `fastboot getvar secure` | Whether secure boot is enforced. |
| `fastboot getvar partition-size:lk_a` / `:boot_a` / `:init_boot_a` | Confirms partition presence/sizes (no write). |
| `fastboot oem device-info` (if supported) | Lenovo may report lock/verity flags. |

> Do **not** run `fastboot flashing unlock*`, `fastboot flash`, `fastboot erase`, or `fastboot oem …`
> write-style commands in Phase 0 — those are device-altering.

### In BROM/Preloader (optional, verify way-back exists — read-only)
- Confirm the tablet enters **Preloader download mode** and that mtkclient/SP Flash Tool **detects**
  it (don't write). Confirms the BROM rescue path is available before any risky flash. Note it will
  likely demand the signed `DA_BR.bin` + `da.auth` to go further — obtaining those is a prerequisite,
  not a Phase-0 action.

---

### Source index
- `third_party/boot/TB375FC-LK-patch/TB375FC_LK_patch.py` (full read), `…/README.md` (full read)
- `third_party/lenovo/android_device_lenovo_TB375FC/BoardConfig.mk`, `README.md`, `GAPPS.md`,
  `tb375fc-stock-vendor-props.mk:117`, `rootdir/etc/twrp.flags`→(OrangeFox tree), `fstab.mt6897`,
  sepolicy (`init.pstore_blk.sh`, `pstore_block_device`, `seccfg_block_device`)
- `third_party/lenovo/android_device_lenovo_TB373FU/{BoardConfig.mk,README.md}`
- `third_party/lenovo/TB375FC_OrangeFox_device_tree/{README.md,BoardConfig.mk,recovery/root/etc/twrp.flags}`
- `third_party/lenovo/tb375fc-pixelos-port/README.md:72-74` (DA_BR.bin, da.auth, unlocked BL)
- `third_party/hakios/xnu-kernel-mtk-helio/docs/porting.md`, `tools/xnu-cycle.sh`,
  `tools/system-flash.sh`
- Web (relayed by subagents): GitHub `LosSantosPro/android_device_lenovo_TB375FC/releases` (HTTP 200,
  unlock recipe + "SN auth error"); mtkclient `brom_config.py` key `0x1203` MT6897 (HTTP 200);
  **XDA thread `…4717695/` = HTTP 403, not read first-hand.**
