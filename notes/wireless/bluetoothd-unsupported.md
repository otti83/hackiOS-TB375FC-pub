# iPadOS 17.7.11 `bluetoothd`: why the stack says "Unsupported" (v113e)

Status: read-only static analysis, 2026-12-05. Nothing built or run. Binary: `/root/osmnt/root/usr/sbin/bluetoothd` (21H461, same file
as `bluetoothd-17-bridge.md`). All addresses are bluetoothd VAs (file offset = VA − 0x100000000). Helpers: the working directory (not included) `btd2/`
(`xref.py`, `bdis.py`, `up.py` caller tree, `vmsites.py`, `mgk.py` MobileGestalt keys, `cls.py` objc classrefs).

## 0. Result

**The VM mode is the cause. It does not let an unknown product through; it is Apple's "Bluetooth is not available in a VM" path.**
`kern.hv_vmm_present = 1` (from ADT `/defaults/vmm-present`) makes the chip-init step return *failure on purpose*, the power manager
stores power state 3, which maps to manager state 2 = "Unsupported", and the stack (StackManager → HCI transport → UART.SK) is
never started. That is why the bridge says `client no`. In parallel the CoreBluetooth controller object is a fake
`CBStackControllerVMStack`, which is why `GetControllerInfo` says "PoweredOn" with dummy values while every scan fails with
`BT_ERROR_SERVICE_NOT_STARTED`.

This corrects `bluetoothd-17-bridge.md` §0.3 / §2.1 / §1.4 "VM mode": the factory part there is right (chipset 1), but the
conclusion "the first attempt needs no bluetoothd patch" is wrong. MobileGestalt, IORegistry, plists and BlueTool are not the cause.

## 1. Condition chain (startup → "Unsupported")

| Step | Where | VM flag = 1 (now) | VM flag = 0 |
|---|---|---|---|
| VM flag | sysctl `kern.hv_vmm_present` read once `0x10037796c`, cached byte `0x10093eb88`, getter `0x10037792c` = vtable+0x108 of the platform singleton (`0x10003b1f0` → `[0x10093e708]`) | 1 | 0 |
| main: "BT available" check | `0x10009992c` (main), call at `0x100099d38` | skipped, logs "…Virtual Machine, so skipping check for Bluetooth available" | needs a non-zero local address **and** (`/dev/cu.bluetooth` or `/dev/uart.bluetooth` or IOService `marconi-bt`/`bluetooth`), else `errx("No bluetooth on this device.")` (`0x10009a36c`). We pass this. |
| chip model | factory `0x10031ad30`, VM test at `0x10031cc90` | chipset 1 (BCM_4350C2) | unknown ProductType → "Unknown platform" → no model (crash later) |
| CB controller class | `0x100096a08`: `csel` at `0x100096a34` between classrefs `0x100911f18` / `0x100911f20` | **`CBStackControllerVMStack`** (simulated controller: pref `defaultPoweredState` in `com.apple.BTServer`, notify `com.apple.bluetooth.state`) | `CBStackControllerBTStack` (real) |
| **async power init** | `0x1004379cc` ("Beginning asynchronous power init") calls initChip `0x100438790` at `0x100437a34`; `tbz w0,#0` → `0x100437aac`: `str 3, [this+0x70]` | **initChip returns 0 → power state 3** | initChip runs model vtable[0] (BlueTool `boot` script) in a retry loop; success → returns 1 |
| initChip | `0x100438790`: `0x1004387c4` VM getter; `cbz w0` at `0x1004387d8`; VM branch logs "…so skipping chip initialization" (`0x1006e0098`) and jumps to the exit, where `0x100438a54 eor w0, w20, #1` with w20 = VM flag = 1 → **returns 0** | returns false | returns true only after the boot script succeeds; result 2 / 0xd5 → `_exit(1)`; other errors retry forever |
| power state → manager state | `0x100073d84` (logs "Power state changed. PowerState:%d managerState:%d"), jump table `0x10050462c` | PowerState 3 → **managerState 2 "Unsupported"** | 0 → 4 PoweredOff, 1 → 5 PoweredOn, 2/4 → stored value |
| stack start | power on `0x100437f18` → StackManager `0x10045b58c` ("Starting up StackManager") → `0x100459864` → `0x1000ffd80` → `0x10016bbc8` (stack init) → `0x10015f17c` → transport select `0x1001d104c` → H4BC → UART.SK open `0x1000ddaa8` | **never reached** | reached after power on |

Matching device log rows (v113e): `Power state changed. PowerState:3 managerState:2`, `state "Unsupported"`, `Returning bluetooth
power state: deadbeef` (`0x1000282fc`: the local-device power query fails, so the caller's 0xdeadbeef init value is printed),
`GetControllerInfo: … BlSt PoweredOn …` (VMStack), `Scan start failed: … SERVICE_NOT_STARTED`. "BluetoothState: 0/2" comes from
SPOwner (FindMy), not from the stack. Missing rows before 51.97 s would show "skipping chip initialization".

All VM-flag readers in bluetoothd (4 call sites through `0x10003b1f0` + the factory through `[0x10093e708]` directly):
`0x100096a10` (controller class), `0x100099d38` (main check), `0x100437c7c` (skip chipset power cycle; harmless), `0x1004387c4`
(initChip), `0x10031cc7c` (factory).

## 2. Things ruled out

- **MobileGestalt:** bluetoothd asks only `DeviceClass`, `DeviceClassNumber`, `ProductType`, `ProductVersion`, `BuildVersion`,
  `ReleaseType`, `MarketingDeviceFamilyName`, `UserAssignedDeviceName`, `WSKU`, `DeviceSupportsAOP`, `HasBaseband`,
  `cellular-data`, `assistant`, `wapi`, `ThreadRadioCapability`, `bluetooth-le` (only in CloudPairing init `0x1004a059c`), one
  obfuscated key `2zyzecwSf2ZYRpB3tuQhOQ` (platform-model virtual `0x100371614`, not on this chain) and `MGGetProductType` (factory).
  No "bluetooth"/"HasBluetooth" gate before stack start. The Data-volume MG cache is therefore not the cause.
- **IORegistry:** only the main check (passes: service `bluetooth` + address) and the transport properties used after power on.
- **Plists/defaults:** the saved power state (read through model vtable +0x50/+0x60 into `this+0x74/0x75`) only chooses power on
  vs. PoweredOff *after* initChip succeeded.
- **BlueTool:** not contacted in VM mode (initChip exits before the loop). Needed only if VM mode is turned off.

## 3. Fixes, ranked

1. **bluetoothd patch, keep VM mode (smallest; recommended).** Plain arm64, single-word swaps:
   - P1 (required) `0x100438a54` (file `0x438a54`): `eor w0, w20, #1` `52000280` → `mov w0, #1` `52800020`. initChip reports success
     in VM mode; BlueTool still not used; power init continues (saved state on → power on → StackManager → H4BC → UART.SK).
     initChip has no other return path (failures retry or `_exit`), so this only changes the VM case.
   - P2 (recommended) `0x100096a34` (file `0x96a34`): `csel x8, x8, x9, ne` `9a891108` → `mov x8, x9` `aa0903e8`. CoreBluetooth
     daemon uses the real `CBStackControllerBTStack` instead of the fake VM controller (needed for Settings/CBController power and info).
   - Side effect: `0x10043975c(this, 1)` (chip-boot-state notification) is not sent in the VM branch. Low risk; watch for it.
   - Delivery as in `bluetoothd-17-bridge.md` §3: re-sign with the original identifier/entitlements, owner trust cache, swap the
     file at `/usr/sbin/bluetoothd` (needs a `/usr/sbin` union or single-file bind = kernel change → reviewer review).
2. **Kernel: hide the VM flag from bluetoothd only** (e.g. `kern.hv_vmm_present` = 0 for that process; AMFI keeps the ADT value).
   Not enough alone: the factory then finds no model for our ProductType (`0x10031cc90` path) and initChip needs BlueTool. Needs
   also the factory patch (`0x10031cc90` `cbz` → `nop`, chipset 1) and a BlueTool replacement answering `result` 0. More work than 1.
3. **ADT `vmm-present = 0`:** same as 2 for bluetoothd, and breaks AMFI (the reason it is set). Not recommended.
4. **MobileGestalt cache / Data volume:** no change needed. Reading it would need a dump of the tablet's Data partition, an APFS
   mount of the Data volume (and its per-file keys if the files are class-protected), then
   `/private/var/containers/Shared/SystemGroup/systemgroup.com.apple.mobilegestaltcache/Library/Caches/com.apple.MobileGestalt.plist`
   (`CacheExtra` with obfuscated keys). Not attempted; not on the failing path.

## 4. What the next run should show (after P1 + P2)

hk-oslogd (bluetoothd): "skipping chip initialization", then "Beginning asynchronous power on" (if the saved state is on; else
PoweredOff until the Settings switch), "Starting up StackManager", "HCI Transport is set to H4BC", "Stack initialization complete".
Kernel: `client yes`, channel spec, host opcode `fc01` then `0c03`. Capture bluetoothd rows from its start (they were missing
before 51.97 s in v113e).
