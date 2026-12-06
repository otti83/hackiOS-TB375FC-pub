# iPadOS 17.7.11 (21H461) `bluetoothd`: what it needs, and the bridge plan (draft)

Status: read-only static analysis + draft design, 2026-12-05. Nothing built, nothing run, no review yet (reviewer first, per policy).
Inputs: `/root/osmnt/root/usr/sbin/bluetoothd` (9,893,760 B, sha256 `3f1e4493…5b758df4`, UUID `0F836381-D07B-36E4-9DBB-8A44782B9C14`),
`/usr/sbin/BlueTool` (UUID `621E1E36-…3880`), launchd plists from the same root (21H461, see `apple80211-17-abi.md` §1).
Tools: `llvm-objdump`, `ldid -e`, capstone; helper scripts in the working directory (not included) `btd/` (`xref.py`, `bdis.py`, `bl.py`, `dump.py`).
All addresses below are bluetoothd VAs (`__TEXT` at 0x100000000, file offset = VA − 0x100000000).

**Both binaries are thin arm64 (cpusubtype ALL, no arm64e, no PAC).** Patching, if ever needed, is plain instruction swaps.

## 0. Summary

1. **Transport = H4BC over UART.SK, same as 16.5.** `transport-encoding` defaults to **3 (H4BC)** when the `bluetooth` service has
   no such property. bluetoothd opens kern_control `com.apple.uart.sk.bluetooth`, sets the channel spec `{1024, 63, 63}`, reads the
   channel UUID, `os_channel_create(uuid, 0)`, then TIOCGETA/TIOCSETA (result ignored). QcaBluetooth `qbt_transport.c` already
   implements exactly this kernel side.
2. **IORegistry:** an IOService named `bluetooth` (or `marconi-bt`) with `local-mac-address` (6 B). `transport-encoding` (u32, 3)
   and `transport-speed` (u32) are optional. 16.5's `HakiosBluetooth.cpp` is enough.
3. **Our ADT sets `/defaults/vmm-present = 1`, so `kern.hv_vmm_present` = 1 and bluetoothd runs in its "Virtual Machine" mode.**
   In that mode, on 17.7.11: an unknown product gets the default model (chipset 1 = `BCM_4350C2`) instead of a null model,
   chip boot through BlueTool is skipped, the power cycle is skipped, and power on/off succeed without BlueTool.
   **So the first attempt needs no bluetoothd patch and no BlueTool replacement.** (QcaBluetooth on 27 had to patch the VM
   check *out*; on 17 the same flag is what lets an unknown product through.)
4. **BlueTool's reply is not used for routing on 17.** Only `result` matters (0 = ok); `manufacturer`/`firmware` only build an
   analytics string `"%lld/%s"`. This is unlike 27 (QcaBluetooth answers manufacturer 29 and patches type routing).
5. **Controller type:** chipset 1 → Broadcom VSC family (`bcm_vsc.c`). bluetoothd will send Broadcom VSCs: first `0xFC01`
   (Write_BD_ADDR, *before* HCI_Reset) and later many others. The MT6897 firmware must never see Broadcom OGF-0x3f commands
   (opcode collisions with MediaTek vendor commands). The kernel bridge answers all of them itself (16.5's `skel_quirks`, made
   stricter) and translates `0xFC01` into MediaTek's `0xFC1A`.
6. **Plan:** turn `Mt6897BtProbe` into a persistent BEIF transport + port `qbt_transport.c` + the IOService + the VSC answer
   table. First device test: does bluetoothd connect to the control, create the channel and send `FC01` and `HCI_Reset`
   (`01 03 0c 00`), and does our Reset answer reach it? Userland stays stock.

## 1. How bluetoothd 17.7.11 finds and opens the controller

### 1.1 Transport selection (`0x1001d104c`)

- Env `BT_HCI_TRANSPORT` (`name:driver:args`) overrides. Otherwise it logs "BT_HCI_TRANSPORT not set - Attempting to read from
  plist" and calls `0x10015fd24`. That function returns the u32 at `0x100925d60`, whose initial value is **3**. A dispatch_once
  overwrites it from `IORegistryEntrySearchCFProperty(svc, "IODeviceTree", "transport-encoding")` on the service named
  `marconi-bt`, or on `bluetooth` if there is no `marconi-bt` (`0x10015fd64` → `0x10015fd98`).
- Jump table at `0x100722830`: **0 USB, 1 H4, 2 H4DS, 3 H4BC, 4 H5, 5 BCSP→USB, 6 APPLEBT, 7 PCIe Skywalk**. (QcaBluetooth uses
  encoding 1 on 27; on 17 value 1 means plain H4. Use 3 or leave the property out.)
- H4, H4DS, H4BC and H5 all use the same driver table `0x100925608` ("POSIX", open = `0x1000ddaa8`). APPLEBT and PCIe are the
  Apple-chip paths and are not used here.
- H4BC transport table `0x100925798` (name "H4BC" at `0x10078cf66`): init `0x1000e00cc` → driver open, then `/dev/btwake`.

### 1.2 UART.SK open (`0x1000ddaa8`), exact sequence

| Step | Call | Values |
|---|---|---|
| speed | `0x10015fc40` | env `BT_BAUDRATE`, else `transport-speed` from `bluetooth`; ≤115199 or missing → **2,400,000** |
| socket | `socket(PF_SYSTEM=32, SOCK_STREAM, SYSPROTO_CONTROL=2)` | |
| lookup | `ioctl(CTLIOCGINFO 0xc0644e03)` | name `com.apple.uart.sk.bluetooth` (env arg can override the name) |
| connect | `connect(sockaddr_ctl, 32)` | runs as user **mobile** → the control must not be `CTL_FLAG_PRIVILEGED` |
| channel spec | `setsockopt(2, 0x800c5414 IOAOSSKYSETCHANNELSPEC, {0x400, 0x3f, 0x3f}, 12)` | 1024-B slots, 63 TX, 63 RX |
| channel UUID | `getsockopt(2, 0x40105412 IOAOSSKYGETCHANNELUUID, 16)` | |
| channel | `os_channel_create(uuid, 0)`; two kqueues (write, read) on `os_channel_get_fd`; `os_channel_read_attr` | |
| termios | `getsockopt(2, 0x40487413 TIOCGETA, 72)`, `cfmakeraw`, `cfsetspeed`, flow bits, `setsockopt(2, 0x80487414 TIOCSETA, 72)` | **return value ignored** |
| RX thread | `0x10015f0d4` ("RxLoop") | |

Only for a non-default control name does it skip the Skywalk channel and use the socket (TIOCGETA path). 16.5's
skeleton also took `ctl_send` data; 17 never uses `ctl_send` on the SK path.

TX (`0x1000de46c`): one H4 packet (type byte included) per write, ≤ 4096 B, **split across slots of the slot size** (1024).
So the kernel side must treat TX as a byte stream and reassemble H4 frames itself. RX: bluetoothd's H4 parser is a byte-stream
state machine ("RxPacketHeader - bogus packet length"), so any slot chunking works.

`/dev/btwake` (`0x1000dd9f0`): `open(O_RDONLY)` on wake, `close` on sleep. A failed open only logs "Unable to turn on BT)_WAKE
signal" (no error path). Optional: a dummy char node (as 16.5) silences it.

### 1.3 IORegistry

| What | Where | Needed |
|---|---|---|
| service name `marconi-bt` then `bluetooth` | `IOServiceNameMatching` (`0x10015fd64`, FindLocalMacAddress `0x10009992c`) | yes: `bluetooth` |
| `local-mac-address` (OSData 6) | `0x10009abc0` (search on the service itself first, IODeviceTree plane); also chip vtable+0x20 `0x1002f1110` "DeviceTree address" | yes (else self-generated address / plist `SelfGeneratedLocalAddress`) |
| `transport-encoding` (u32 LE) | `0x10015fd98` | optional; if set, **3** |
| `transport-speed` (u32 LE) | `0x10015fc40` | optional (ignored by our pipe) |
| `/dev/cu.bluetooth`, `/dev/uart.bluetooth` | `access()` in the non-VM path of FindLocalMacAddress; either a node **or** the service passes | no |
| `bluetooth-pcie`, boot-arg `wifibt-external=` | `0x1002f05f4` "simple and fast" PCIe boot | must stay absent |

Non-VM mode also refuses an all-zero address (`0x100099d88`). VM mode skips that check ("skipping check for Bluetooth available").

### 1.4 BlueTool (`com.apple.BlueTool`)

- Job: `/usr/sbin/BlueTool -R`, user mobile, `MachServices {com.apple.BlueTool}`, no RunAtLoad (started on demand).
  Entitlements: sandbox profile `BlueTool`, IOKit user clients `AppleBTHciUC`, `AppleBluetoothModuleUserClient`, … (Apple hardware).
- Client `0x1002ef860`: XPC to `com.apple.BlueTool`, `{kMsgId: "RunBuiltinScript", kMsgArgs: {script, btaddress}}`
  (builder `0x10025154c`); `RunCommand` `{command}` → `output` (`0x1002f0268`, diagnostics only).
- Scripts: `boot` (bootChip `0x1002f0534`), `init` (powerOn `0x1002f0de4`), `deepsleep` (powerOff `0x1002f0e88`).
  bootChip first tries the PCIe path (`0x1002f05f4`), which returns 0xb without `bluetooth-pcie`, and then runs the `boot` script.
  powerOn/powerOff run their script **only when the stored status (`[chip+0x58]`) is 0xb**; otherwise they return the status.
- Reply parser `0x1002efcdc`: `result` 0 → status 0; `result` 10 or 13 → status 2 = "Unknown platform/chipset/manufacturer
  combination, restarting" (`0x1006cb088` "Couldn't find a platform / chipset / firmware combination…"); other non-zero → status 1
  ("Init failed, still in high power"); no dictionary → 0xd5 ("timed out booting the chip, restarting"). `firmware` and
  `manufacturer` → `snprintf("%lld/%s")` for analytics only. initChip loop: `0x100438790`.
- **VM mode** (§2.1): initChip returns at once ("skipping chip initialization", `0x1006e0098`). The status stays 0 (constructor
  `0x10031aa44` zeroes +0x58), so powerOn/powerOff return 0 and **BlueTool is never contacted**.
- If we ever leave VM mode: a replacement answering `result` 0 to every `RunBuiltinScript` is enough. QcaBluetooth's
  `userland/BlueTool.c` (63 lines) fits as is, with our sysctl names. 16.5 answered from inside the real BlueTool
  (`inject.c bluetool_serves`, manufacturer 15, firmware "MT6631").

## 2. Controller type handling

### 2.1 VM flag and the platform factory

- `kern.hv_vmm_present` → byte `0x10093eb88` (`0x10037796c`, getter `0x10037792c`, singleton vtable+0x108). In our XNU,
  `bsd/kern/hvg_sysctl.c` returns `IODTGetDefault("vmm-present")`, and board.toml `[adt.defaults.u32] vmm-present = 1` (needed
  for AMFI) → **1**.
- Factory `0x10031ad30` (model singleton `0x10093e6e8`): env `BT_CHIP="ACI BT"` → chipset 2000; else a long chain of
  `MGIsDeviceOneOfType(hashes)` → `new model(0x588)`, `ctor 0x1002d50e4(model, chipset)` with chipset 0x13–0x17 (BCM 43xx),
  0x7d0–0x7d2 (Apple M chips), etc. No match:
  - VM flag set → "Bluetooth is running inside a Virtual Machine, so using default chip initialization" → **chipset 1** (`0x10031ccc8`).
  - VM flag clear → "Unknown platform 0x%08x detected" (`0x10031cd10`) and **no model** (the 27 crash QcaBluetooth patched).
- Chipset names (`0x100301cb4`): 1 = `BCM_4350C2`; 2000–2002 = `APPLE_M1/M2/M2_5`.
- Unknown: our `MGGetProductType()` value (MGCopyAnswer("ProductType") aborts on this image). If it matches a real iPad, the
  model is that iPad's chipset (still BCM for 0x13–0x17, ACI for 0x7d0+). bluetoothd's own log says which line ran.

### 2.2 VSC family and registration

- Chipset setter `0x1001e1dc8` (accepts 1…0xf9f; initial `0x100927754` = 0xffff) is called from `0x100302d5c` with the
  model's `[+0x2a8]`. `0x1001e1cdc`: 1–1999 → Broadcom VSC (`0x1001a5e88`), 2000–3999 → ACI VSC (`0x100113c48`), else only
  "Invalid chipset" (non-fatal).
- Broadcom vendor op table around `0x1008d56a0` (e.g. `0x1001a46c0` = Write_BD_ADDR `0xFC01`). The send helper is `0x100050818(ocf, …)`;
  its 358 call sites use **222 distinct OCFs** (2 sites with a non-constant OCF) (catalogue, not all sent at init). Vendor events: `0x1001e1e94` handles events
  0x0e/0x0f/0xff for the VSC layer.

### 2.3 HCI init chain (table `0x1008d4640`, standard commands by descriptor index; descriptor table `0x100925dc0`, 24-B entries,
same layout as 27: `u16 type, u16 opcode, u16 support-bit`)

`be4` (start) → **Write_BD_ADDR (vendor, `0xFC01` for BCM, only if the address is non-zero)** → HCI_Reset → Read_Local_Version →
Read_Local_Supported_Commands → Read_BD_ADDR → Read_Local_Features → Read_Local_Extended_Features → LE_Read_Local_Features →
Set_Event_Mask → Set_Event_Mask_Page_2 → LE_Set_Event_Mask → Write_Simple_Pairing_Mode → Write_LE_Host_Supported →
LE_Read_Buffer_Size v2/v1 → LE_Read_Max_Data_Length → LE_Read_Supported_States → LE_Read_Filter_Accept_List_Size →
Read_Buffer_Size → LE_Read_PA_List_Size → LE_Set_Host_Feature (CIS, subrating) → LE_Set_Default_Subrate → Host_Buffer_Size →
Host_Flow_Control → Write_Default_Erroneous_Data_Reporting (`0x0c5b`, descriptor 0x7c, support bit octet 18 bit 3, as 27).

- A failed step goes to chain-fail (`0x100181a48` with status ≠ 0). Exceptions: Reset ("ignoring error and continuing"),
  Read_BD_ADDR 0x274, Host Flow Control ("unsupported (ignoring)", so 17 does **not** need 27's host-flow patch).
- Commands are gated by the controller's Supported Commands bitmap (16.5 had to OR in LE octets 24–28 for MT6631).

### 2.4 Broadcom VSCs and what fails with a non-Broadcom controller

- 16.5 on MT6631 (same stack family) saw: every OGF-0x3f answered "Unknown HCI Command" → "VSC stall detected", restart about every 17 s
  (reason 3602). The answers that worked: Command Complete status 0 plus exactly the bytes the parser reads: `0xFD48` 1 B,
  `0xFCE2` (sub 0x15/0x36) 16 B, `0xFD1B` 64 B (first byte 0x51), all others 0 B (data on `0xFCE9` broke the next command);
  `0x0c5b` faked as success; Supported Commands OR-ed.
- All of those OCFs exist in 17.7.11 (`fce2` 48 sites, `fce9` 40 sites, `fd1b` 1, `fd48` 1, `fc01` 1). The 16.5 table is the
  starting point; the exact list for 17 has to come from the first run's log (kernel logs each host VSC opcode, first N).
- New on 17 compared with what 16.5 recorded: `0xFC01` is sent first, before HCI_Reset, whenever bluetoothd has an address.
- Safety rule for the bridge: **no OGF-0x3f command from bluetoothd reaches the MT6897 firmware.** MediaTek uses OGF 0x3f for
  its own commands (WMT `0xFC6F`, set-address `0xFC1A`, …), so a Broadcom opcode could mean something else. The kernel answers
  them all locally (table: opcode → return length + fixed bytes; unknown → status 0, 0 B, logged). Only `0xFC01` is translated
  to `0xFC1A` with the same 6-byte little-endian payload (Linux `btbcm_set_bdaddr` and `btmtk_set_bdaddr` both send `bdaddr_t`).
  The completion goes back as opcode `0xFC01`. The kernel also re-sends `0xFC1A` itself after every HCI_Reset completes, and
  swallows that completion (unknown whether MediaTek's Reset keeps the address).
- Events: WMT event 0xE4 and vendor event 0xFF from the MediaTek firmware are not forwarded. The BCM VSC layer would parse
  them as Broadcom.

### 2.5 QcaBluetooth on 27 vs what 17 needs

| 27 patch (`tools/native_ios27.py`) | 17.7.11 |
|---|---|
| factories `mov w1,#15` → type 0; unknown product falls through | VM mode already gives chipset 1; nothing to patch while `vmm-present=1` |
| VM check returns false | **not wanted** (VM mode is what helps); alternative set in §4.3 |
| registration accepts type 0; type 0 clears vendor ops/hooks/opcodes | no type 0 on 17; Broadcom family answered in the kernel instead |
| optional `0x0c5b` via support bitmap | answer `0x0c5b` locally if MediaTek rejects it (16.5 did) |
| host flow / erroneous-data callbacks forced ok | host flow already ignored on 17; erroneous data: kernel answer |
| H4 pre-stop dereference | not present in the same form on 17 (the H4BC teardown `0x1000e0174` just closes btwake + driver) |
| volatile root keys (keychain) | unknown on 17; 16.5 needed keybagd up (`aks_keys`). Watch for root-key restarts |
| address-refresh / ext-scan / capability adapter (Type0.c) | Broadcom path keeps Apple's capability model; revisit only if LE scan/adv fails |

## 3. Code signing and trust

- Phase 1 needs **no userland change**: stock bluetoothd and stock BlueTool (never called in VM mode) from the sealed root.
- If a patched bluetoothd or a BlueTool replacement is needed later:
  - Sign with the original identifier and entitlements (`ldid -S<ents> -Icom.apple.bluetoothd -Hsha256`). bluetoothd has 142
    entitlement keys, among them `platform-application`, `com.apple.private.sandbox.profile:embedded`,
    `com.apple.private.skywalk.register-user-pipe`. Add the cdhash to the owner trust module (`trust-append-module.py`,
    board.toml `trust_cache_sha256` pin, as gpu-owner-trust / hk-oslogd).
  - Delivery: launchd uses its job cache, so overlays in `/System/Library/LaunchDaemons` are ignored (v93/v95). The jobs
    `com.apple.bluetoothd` → `/usr/sbin/bluetoothd` and `com.apple.BlueTool` → `/usr/sbin/BlueTool -R` are already in the
    cache, so swapping the **file at that path** is enough. `/usr/bin` already has the `hakios-usrbin-union.patch` (hosl=1). A
    second union over `/usr/sbin` (or a single-file bindfs) is a kernel change → reviewer review.
  - Plain arm64: patches are single-word swaps; no PAC/IA-key work like QcaBluetooth's arm64e patcher. Chained fixups only
    matter if a pointer is edited.
- 16.5 lesson: launchd panicked on exec of a non-platform binary; on 17 a trust-cache cdhash makes it platform (hk-oslogd runs
  this way).

## 4. Plan

### 4.1 Kernel (`Mt6897Bluetooth`, from `Mt6897BtProbe.cpp` + `qbt_transport.c`)

1. **Persistent BEIF transport.** Keep the probe's chain (ADD/RING/PWR/ROM/OWN/WMT function on), then drop the 60 s deadline
   and the OFF teardown. Add one worker thread that owns the ring:
   - Host → controller: take bytes from `qbt_transport_tx_take`, reassemble H4 (types 1/2/3/5), run the command filter (§2.4),
     push whole frames (`tx_frame`), doorbell.
   - Controller → host: poll C2H (start at 1 ms, back off to 4 ms when idle), reuse the probe's reassembler, filter 0xE4/0xFF
     events, rewrite completions of translated or faked commands, then `qbt_transport_receive`.
   - SW IRQ status every 20 ms as now. Later: SPI 614 through the AIC/GIC path, with wake-on-IRQ instead of polling.
   - Never fw own (0190), never BGF power-off while Wi-Fi holds CONNSYS (0088).
2. **UART.SK:** port `qbt_transport.c` almost verbatim (APSL-2.0). Its KPI calls match xnu-10063 (`kern_nexus_controller_register_provider`,
   `alloc_provider_instance`, `bind_provider_instance(…pid…)`, `kern_pbufpool_create` checked in `nexus_kern.c` / `pbufpool_kern.c`).
   Changes: TIOCSETA accept-all (bluetoothd sends 2,400,000 and ignores the result); `power` op = WMT function on if off;
   sysctls renamed `kern.hbt_*`; register the control at boot after function on (bluetoothd starts at RunAtLoad).
3. **Command/answer filter** (~150 lines): the VSC table (16.5 values to start), the `FC01→FC1A` translation plus re-apply after
   Reset, `0x0c5b` fallback, Supported-Commands OR only if needed (log the raw bitmap first), and a log of host opcodes
   (first 64, never ACL payloads or addresses).
4. **IOService `bluetooth`:** `HakiosBluetooth.cpp` (77 lines): `local-mac-address` = Wi-Fi MAC + 1 (or nvdata later), plus
   `transport-encoding` = 3. Optional `/dev/btwake` stub.
5. Sizes: about 1.6–1.8k lines in total, about 600 of them new (probe 783 → about 900; qbt_transport 471; filter 150; IOService 80).

### 4.2 Userland (phase 1: nothing)

Stock bluetoothd and BlueTool. Jobs that must run: bluetoothd, keybagd/securityd (root keys), tccd, wifid (16.5: antenna VSC
otherwise stalls; with kernel-answered VSCs this may no longer matter). Read bluetoothd's os_log with hk-oslogd (subsystem
`com.apple.bluetooth`).

### 4.3 Fallbacks (only if the log says so)

| Symptom | Fix |
|---|---|
| "Unknown platform 0x… detected" (VM flag not seen) or VM mode misbehaves | patch A: `0x1003779ac` `cset w8,ne` (`1a9f07e8`) → `mov w8,#0` (`52800008`) **and** `0x10031cc90` `cbz w0,0x10031cd10` (`34000400`) → `nop` (`d503201f`): VM off, unknown product → chipset 1. Then BlueTool is needed: QcaBluetooth BlueTool.c answering `result 0` |
| a product match picks an ACI chipset (2000+) | `BT_CHIP` can't be set (job cache); patch the chosen ctor's `mov w1` to 1 |
| scans deliver nothing to apps | check 16.5's `bt_entry_fix` equivalent on 17 (scan entry foreground flag); not analysed |
| root-key restart loop | 27's `volatile_root_keys` idea; locate `readRootKeys` on 17 |

### 4.4 Order, tests, risks

Order: (a) probe already proven (HCI 14, manufacturer 70). (b) persistent transport + filter, still with no client, run with
a kernel self-test: HCI_Reset every 30 s answered over 300 s, ring stats stable. (c) + UART.SK + IOService: **first bluetoothd
test** (300 s, unattended). Pass criteria in the kernel log: `connect … pid` (bluetoothd), `channel spec buf=1024 slots=63/63`,
TIOCSETA line, host opcodes `fc01` then `0c03`, our Reset completion delivered, then the init-chain opcodes in §2.3 order.
In hk-oslogd: "HCI Transport is set to H4BC", "running inside a Virtual Machine, so using default chip initialization", no
"HCI initialization failed". (d) Settings switch / `bt_test` state 5 / LE scan. (e) pairing, A2DP, HID.

Risks:
1. VM mode is Apple's VM path; other VM-only branches may disable features. Each one prints "Virtual Machine" in the log.
2. Unknown VSC reply lengths on 17 → "VSC stall detected" restarts; mitigated by the per-opcode table + logging; may need a few
   runs (payload-only changes, quick).
3. MediaTek `0xFC1A` semantics after Reset; `0x0c5b`/Supported-Commands gaps on MT6897 (not yet measured).
4. Polling cost and latency until SPI 614 is wired; A2DP needs the IRQ path.
5. BT toggle off → bluetoothd closes the channel; the controller stays on (as 16.5). Power saving later.
6. Shared CONNSYS with Wi-Fi: BT stays up for the boot; no BGF power-off (0088).
7. Keybag/securityd state on this image for bluetoothd's identity root keys.

## 5. 16.5 / 17.7.11 / 27 at a glance

| | 16.5 (HakiOS MT6768) | 17.7.11 (this) | 27 (QcaBluetooth) |
|---|---|---|---|
| transport | H4BC, UART.SK kpipe | H4BC (default encoding 3), UART.SK kpipe, spec 1024/63/63 | UART.SK kpipe, encoding 1 |
| ctl data path | channel (+ ctl_send seen) | channel only | channel only |
| BlueTool | injected into real BlueTool, manufacturer 15 | not called in VM mode; result-only reply otherwise | replacement, manufacturer 29, sysctl power-on |
| controller type | Broadcom path + kernel quirks | VM default chipset 1 (BCM_4350C2) + kernel VSC answers | patched to type 0 + Type0 capability dylib |
| bluetoothd patches | scan-entry fix (offset hook) | none planned for phase 1 | ~20 sites, arm64e |
| arch | arm64e | **arm64** | arm64e |
