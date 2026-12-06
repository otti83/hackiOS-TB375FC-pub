# The Apple80211 ABI of iPadOS 17.7.11 (21H461), and porting the 16.5 emulation

Investigation date: 2026-12-05. Read-only static analysis (no build, git, adb, or real device was used).
Compared against: `hakios_apple80211.c` / `hakios_net.c` / `HakiosWLAN.cpp` in `third_party/hakios/xnu-kernel-mtk-helio/kernel/overlay/`
(modeled on the IO80211.framework of 16.5 = 20F66; the `_Static_assert` records the 20F66 sizes).
**The 16.5 IO80211.framework itself is not at hand**, so every "16.5 value" is a value written in the hakios source.

## 0. Conclusions (summary)

1. **The IOCTL path still exists in 17.7.11.** If the user client cannot be opened, IO80211.framework
   prints "Falling back to IOCTL path" and switches to `SIOCSA80211` (0x802869c8) / `SIOCGA80211` (0xc02869c9).
   `struct apple80211req` (40 B: name 16, type @16, val @20, len @24, data @32) is the same too.
   For events as well, without a user client it goes back to a PF_SYSTEM kern_event (vendor 1, class 6, subclass 1).
2. **How wifid finds the interface is also the same.** wifid searches with `IOPropertyMatch {IO80211InterfaceRole = Infrastructure}`.
   SystemConfiguration regards it as Wi-Fi if the parent satisfies `IOObjectConformsTo("IO80211Controller")`.
   Therefore `HakiosWLAN.cpp` can be used as is.
3. **The size of the structures changed in 3 places** (16.5 → 17.7.11).
   - SCAN_REQ (10): 5456 → **5520 B**. A scan UUID string (64 B) was added at +0x154c.
   - SCAN_RESULT (11) and CURRENT_NETWORK (103): 1164 → **1228 B**. A UUID (64 B) was added at +0x48c.
   - ASSOCIATE (20): 592 → **856 B**. The layout of the first 0x88 B (up to the key) is the same.
   Of these, **only SCAN_REQ always fails with today's hakios** (because it returns EINVAL on `req_len != sizeof`).
4. **How STATE (13) is received differs from the hakios implementation.** 17.7.11 reads the state from +4 of an 8 B
   buffer `{version, state}`. hakios returns only `req_val`, so on 17 it always looks like INIT (0).
5. **No change is needed on the kernel side (xnu-10063.141.1).**
   - It reaches the driver through the path `ifioctl()` default branch → `pru_control` (in_control returns EOPNOTSUPP) → `ifnet_ioctl()`.
   - `KEV_IEEE80211_CLASS` (6) exists.
   - `ifnet_allocate_extended`, `IFNET_INIT_LEGACY`, `IFNET_INIT_NX_NOAUTO`, and `IFNET_SUBFAMILY_WIFI` exist.
   - Our kernel.macho contains no kexts of IONetworkingFamily or IO80211Family. So the class names do not collide.
6. It has not become Skywalk-only. The wifid log strings mention "IO80211SkywalkInterface", but the matching dictionary is properties only.
   Staying with a legacy ifnet (NX_NOAUTO) is fine.

## 1. Materials and methods used

| Item | Location (WSL UniXNU-Build) |
|---|---|
| Root of 21H461 (SystemVersion 17.7.11 / 21H461) | `/root/osmnt/root` (`/mnt/i/hakios-build/ipsw-21H461/044-76040-038.dmg` mounted with fsapfsmount) |
| dyld shared cache (cryptex) | `/root/osmnt2/root/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64*` (`044-76034-038.dmg`). `/root/dsc` and `/root/dsc2` are only partial |
| wifid | `/root/osmnt/root/usr/sbin/wifid` (2,593,808 B, outside the DSC) |
| XNU | `/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/.cache/xnu-work` (`xnu-10063.141.1`) |
| Tools | `llvm-objdump`, `llvm-nm`, `llvm-mc`, `strings`, a small DSC reader written in Python (kept in the working directory (not included); there is no `ipsw`) |

Locations in the DSC:
- IO80211: `/System/Library/PrivateFrameworks/IO80211.framework/IO80211`, 0x1dfd7e000 (subcache `.29`). `__text` is at 0x1dfd7ef5c, size 0x3775c.
- MobileWiFi: 0x1ba472000.
- SystemConfiguration: 0x192462000.
- Local symbols were read from `dyld_shared_cache_arm64.symbols`.
- All addresses appearing below are DSC virtual addresses.

## 2. IO80211.framework (17.7.11): the IOCTL path remains

### 2.1 The bind flow

- **Entry**: wifid uses `_Apple80211Open` → `_Apple80211BindToInterfaceWithParams` (they are in wifid's imports).
- **`_Apple80211Open`** (0x1dfda2164):
  - `malloc`s a 0x7e8 B handle.
  - Opens `socket(?, 2, …)` and puts it at +0 of the handle. This is the socket that issues ioctls.
- **`_Apple80211BindToInterface`** (0x1dfda24b4) → `__Apple80211FindService` (0x1dfd97268):
  - Searches with `IOPropertyMatch {IOInterfaceName = <ifname>}`.
  - Looks at `IO80211VirtualInterfaceRole`.
- **`_Apple80211BindToInterfaceWithService`** (0x1dfda3004):
  - Calls `IOServiceOpen` (0x1dfda3154).
    - On failure it prints "IOServiceOpen failed" at 0x1dfda3518.
    - Then it calls `_Apple80211BindToInterfaceWithIOCTL` at 0x1dfda3760.
    - For 0xe00002e2 it only logs at fault level, but the destination is the same.
  - On success it proceeds with the user client:
    - Builds a 0x3c30 B structure (cmd, data @+8, ifname @+0x3c08, type @+0x3c18).
    - Calls `IOConnectCallStructMethod(selector 0)`.
  - Handle +1753 is the "has user client" flag, and +1756 is the io_connect_t.
- **`_Apple80211BindToInterfaceWithIOCTL`** (0x1dfda3e00):
  1. Checks with `__getIfListCopy` (0x1dfd97354) whether the name is in the list.
     - The list is built with `getifaddrs`, and `lo0` and the like are excluded with strcmp.
     - It issues `SIOCGIFMEDIA` (0xc02c6938) on each interface, and takes only those whose media is `IFM_IEEE80211` (0x80) (`cmp w8,#128` @0x1dfd77c8).
     - An interface with errno 82 (EPWROFF) is excluded with the message "Skipped interface EPWROFF".
  2. It must satisfy `__isVirtualInterface` or `__isInfraInterface`.
     - `__isInfraInterface` (0x1dfd97064) checks `IO80211InterfaceRole == "Infrastructure"`.
  3. Issues `SIOCGIFFLAGS` (0xc0206911).
  4. Issues **`SIOCGA80211` type 12 (CARD_CAPABILITIES), len 16, data = handle+88** (0x1dfda40d8).
     - Returning 0 for this is the condition for bind.
  5. Prints "WARNING: … Falling back to IOCTL path" (0x1dfdcbb4e, xref is BindToInterfaceWithIOCTL+0x3c0).
     - After that it does `strb wzr,[x19,#1753]` (no user client).

### 2.2 The get / set paths

- **`_Apple80211IOCTLSetWrapper`** (0x1dfd86008) / **`_Apple80211IOCTLGetWrapper`** (0x1dfd871c0):
  - If +1753 is set, they use `IOConnectCallStructMethod`.
  - If it is not set, they issue `ioctl(fd, 0x802869c8 / 0xc02869c9, req)` (Set is at 0x1dfd86888).
  - Before that there is a call that only measures time with `SIOCGIFFLAGS`.
- `__isLargeIOCTLNeeded` (0x1dfd85e78) and `__Apple80211LargeIOCTLGetWrapper` are used only for large types (339, 384, 396 and so on; crash tracer and LQM). They are not involved in a basic join.

### 2.3 Events

- `_Apple80211EventMonitoringInit2` (0x1dfd990b8) first tries `_Apple80211EventMonitoringInitIOUC`.
  - If +1756 is 0, it fails with "no user client connected".
- On failure it does the following (0x1dfd991c4-):
  - Opens `socket(32 = PF_SYSTEM, 3, 1 = SYSPROTO_EVENT)`.
  - Issues `ioctl(SIOCSKEVFILT 0x800c6502, {vendor 1, class 6, subclass 1})`.
  - Reads with a dispatch source.
- `__dispatchLinkChangedEvent` (0x1dfda71f4) discards the data if it is under 32 B (`cmp w2,#32`).
  - This matches hakios's `struct apple80211_link_changed` (32 B).
- The event numbers (table of `_convertApple80211EventToString` at 0x1eafcc788) are the same as 16.5:
  - 1 POWER_CHANGED, 2 SSID_CHANGED, 3 BSSID_CHANGED, 4 LINK_CHANGED
  - 9 ASSOC_DONE, 10 SCAN_DONE, 11 COUNTRY_CODE_CHANGED … (up to 226).

### 2.4 The IOCTL number table

From the table of `_convertApple80211IOCTLToString` (0x1eafcb880, 0-480):
- 1-30 have the same names and numbers as hakios's `type_name()`.
- 43 DRIVER_VERSION, 44 HARDWARE_VERSION, 103 CURRENT_NETWORK, 207 CHANNELS_INFO, 254 HW_SUPPORTED_CHANNELS are also the same.
- On 17 the largest number is 480 (BLOCKED_BANDS).

## 3. Length per type (from the jump tables of 17.7.11's `_Apple80211GetWithIOCTL` 0x1dfd8fa54 and `_Apple80211SetWithIOCTL` 0x1dfd9de14)

"val" is a type passed only through `req_val` without using the length (Get reads `[req+20]` after the call).

| type | name | 17.7.11 get | 17.7.11 set | hakios (16.5) | verdict |
|---|---|---|---|---|---|
| 1 | SSID | len 32. Only the returned `req_len` is made into CFData | len variable | returns the name and fixes `req_len` | same |
| 2 | AUTH_TYPE | 16 | — | 16 B | same |
| 4 | CHANNEL | 16 | — | 16 B | same |
| 6 | PROTMODE | 12 | — | none (EOPNOTSUPP) | worth adding (cheap) |
| 9 | BSSID | 6 | 6 | 6 | same |
| 10 | SCAN_REQ | — | **5520** (RawSet, `_Apple80211ScanAsync` 0x1dfd8e7e4) | EINVAL unless exactly 5456 | **must fix** |
| 11 | SCAN_RESULT | **1228** (`__dispatchAsyncScanEvent` 0x1dfd84a98). Ends with EIO or 0xe0820446 | — | returns 1164 | works. Add handling of the UUID |
| 12 | CARD_CAPABILITIES | 16. data starts at +4 (bits 0-120) | — | 13 B | same |
| 13 | STATE | **reads +4 of an 8 B `{version, state}`** (0x1dfd90f84) | — | `req_val` only | **must fix** |
| 15 | OP_MODE | val | — | val | same |
| 16 | RSSI | 52 | — | 52 B | same |
| 17 | NOISE | 52 (same handling as RSSI) | — | none | worth adding |
| 19 | POWER | 24 (count @+4, state @+8) | 24 | 24 B | same |
| 20 | ASSOCIATE | — | **856** (`__performAssociation` 0x1dfd9a9c8) | reads only the first 0x88 | works (fix the comment and the assert) |
| 21 | ASSOCIATE_RESULT | val. 0xffff means "not yet" (0x1dfda8638) | — | val (0 = not yet) | same |
| 22 | DISASSOCIATE | — | 8 | does not check the length | same |
| 27 / 254 | (HW_)SUPPORTED_CHANNELS | 4824 | — | 4824 | same |
| 43 / 44 | DRIVER / HARDWARE_VERSION | 256 | — | 256 | same |
| 51 | COUNTRY_CODE | 3 | 8 | none | worth adding |
| 103 | CURRENT_NETWORK | **1228**. Passed after setting elements_length to 0x400 (0x1dfd92144) | — | returns 1164 | works |
| 207 | CHANNELS_INFO | 10016. flags at +0x12d0 | — | 10016 | same |

### 3.1 Layout of SCAN_REQ (5520 B) (`__getScanData` 0x1dfd8e948)

| Offset | Content |
|---|---|
| +0 | version 1 |
| +4 | bss_type |
| +8 | bssid |
| +0x10 | ssid_len |
| +0x34 | scan_type |
| +0x38 | phy_mode |
| +0x3c | dwell (u16) |
| +0x40 | rest |
| +0x44 / +0x48 | channel count and channels (max 399) |
| +0x1308 | flags (u64) |
| +0x1310 | RSSI threshold (default 0x80000000) |
| +0x1314 / +0x1318 | name count and names (56 B x 10) |
| +0x1548 | short SSID |

- Up to here it is the same as 16.5.
- **+0x154c is new**: the string from `uuid_unparse` (a 64 B area). The same string is also copied to handle+1944 (0x1dfd8e800).

### 3.2 SCAN_RESULT (1228 B)

- The first 1164 B are the same as 16.5.
  - ssid_len @0x60, age @0x84, elements_length @0x8a (the caller puts in 0x400), elements @0x8c.
  - The position read by `__addScanResultToList` (0x1dfd80be4) also matches this layout.
- At +0x48c (1164), the caller passes in the scan's UUID (64 B) (0x1dfd84ab0).
  - The driver learns from this which scan the result belongs to.
  - hakios writes only 1164 B, so the UUID part stays as the caller's value. It does no harm.

### 3.3 ASSOCIATE (856 B)

- The structure is at sp+560.
- Same positions as 16.5:
  - version @0, mode @4, auth_lower @6, auth_upper @8, ssid_len @12, ssid @16, bssid @48
  - key_version @56, key_len @60, key_cipher @64, key @0x48
- RSN IE length @204, IE @206 (passed to `__buildWPAIEForAssocation`).
- New fields were added at +463, +464-, +504, and +580-592 onward (contents not analyzed; hakios does not use them).

## 4. wifid (`/usr/sbin/wifid`)

- **Link targets**:
  - It links `IO80211.framework` as required (`llvm-objdump --dylibs-used`).
  - Imports are `_Apple80211Open / BindToInterfaceWithParams / ScanAsync / AssociateAsync / CopyValue / Get / Set / StartMonitoringEvent / EventMonitoringInit2 …`.
  - It also uses `_ioctl` directly (SIOCGIFMTU, SIOCGIFEXPENSIVE, SIOCSIFNETWORKID).
- **Matching dictionary** (`__objc_dictobj` 0x100236068): `{IOPropertyMatch: {IO80211InterfaceRole: "Infrastructure"}}`.
  - Passed to `IOServiceAddMatchingNotification("IOServiceMatched")` (0x100084ba0).
  - The failure message just says "…IO80211SkywalkInterface failed"; it does not select by class.
  - The BSD name is taken from `IOInterfaceName` ("Could not obtain IO80211Interface bsd name").
- **Types it issues as immediates**:
  - `Apple80211CopyValue`: 12, 15, 27, 29, 42, 44, 79, 106, 207, 248, 254, 386.
  - `Apple80211Get`: 2, 51, 117, 257, 258, 261, 337, 346, 347, 348, 350, 384, 387, 390, 423, 479.
  - `Apple80211Set`: 5, 24, 25, 47, 51, 95, 107, 234, 239, 241, 245, 258, 261, 264, 267, 336, 337, 347, 352, 363, 365, 380-382, 392, 403, 408, 409, 419, 420, 422, 470, 480.
  - `StartMonitoringEvent`: about 60 kinds: 1-14, 30-39, 55-93, 137-218.
  - There are many types that 16.5 did not answer. Most of them are AWDL, SoftAP, LQM, sensing, and 6 GHz types (for example 117 AWDL_SYNC_ENABLED, 423 COUNTRY_BAND_SUPPORT, 479 WIFI_NOISE_PER_ANT, 480 BLOCKED_BANDS).
  - Whether wifid stops when EOPNOTSUPP is returned cannot be determined statically. Verify it with run-time logs (hakios's per-type tally).
- **`_Apple80211GetInfoCopy`** reads 1, 2, 4, 6, 9, 16, 17, 19 with CopyValue (the Settings detail screen).

## 5. SystemConfiguration and XNU

- **SystemConfiguration**:
  - `_processNetworkInterface+0x1b8` (0x19246fd94) tries `IO80211Controller` / `AirPortPCI` / `AirPortDriver` in order on the parent with `IOObjectConformsTo`.
  - `__SCNetworkInterfaceCopyAll_IONetworkInterface` enumerates `IONetworkInterface`.
  - Therefore HakiosWLAN's 2 levels (IO80211Controller ← IONetworkInterface) pass as is.
- **XNU (xnu-work/bsd)**:
  - `ifioctl()` at `net/if.c:3266`:
    - For an unknown cmd, the default branch does `ifunit_ref` from `ifr_name`.
    - It calls `pru_control`, and if that returns EOPNOTSUPP it calls `ifnet_ioctl()` (the default branch in if.c; the default of `in_control` in `in.c` is also EOPNOTSUPP).
    - For this reason **a request for which the driver returns EOPNOTSUPP reaches ifnet_ioctl only once** (in_control does not call if_ioctl).
  - `KEV_IEEE80211_CLASS 6` is in `sys/kern_event.h:100`.
  - `net/kpi_interface.h` has the following:
    - `ifnet_allocate_extended` (line 1302)
    - `IFNET_INIT_LEGACY 0x1`, `IFNET_INIT_NX_NOAUTO 0x4`, `IFNET_SUBFAMILY_WIFI 3`
  - `if_functional_type` at `if.c:874` makes the ETHERNET+WIFI subfamily WIFI_INFRA.
  - The strings `apple80211` / `A80211` are not in XNU (the design of answering on the driver side is the same as 16.5).
- **kernel.macho** (`…/tb375fc/kernel/kernel.macho`):
  - Confirmed with `llvm-nm`: `_ifnet_allocate_extended` (fffffff0075fb1cc), `_ifnet_attach`, `_ifnet_ioctl`, `_kev_post_msg` (fffffff0077c7bf0).
  - Among the 30 components in kernel.json there are no Network, Skywalk, or 80211 kexts. There is also no gMetaClass of `IONetworkInterface`.
  - So even if HakiosWLAN creates classes with the same names, they do not collide.

## 6. What the port must handle, 16.5 → 17

1. **SCAN_REQ is 5520 B** (required).
2. **Also return STATE through the buffer** (close to required; it may affect the "connected" display in Settings and wifid's decisions).
3. **SCAN_RESULT and CURRENT_NETWORK are 1228 B**.
   - It works as is today.
   - By looking at the UUID, we can avoid returning results of old scans.
4. **ASSOCIATE is 856 B**.
   - Reading works as is today.
   - Fix the `_Static_assert` and the explanation.
5. How to answer the types that were added in 17.
   - Add the ones that can be answered cheaply first: NOISE 17, PROTMODE 6, COUNTRY_CODE 51 ("JP").
   - Leave the others as EOPNOTSUPP and decide from logs.
6. Skywalk, user client, and DriverKit are not needed.
   - "No Matches for IO80211Controller, trying dk matching" of `Apple80211GetIOReportingService` is only for IOReport.
7. Return `IFM_IEEE80211` for SIOCGIFMEDIA (done in hakios_net.c).
   - If EPWROFF is returned while power is off, the interface is dropped from the bind. Answer normally even when power is off.

## 7. Porting plan

### 7.1 What is used as is, or nearly as is

| File | Treatment |
|---|---|
| `iokit/Kernel/HakiosWLAN.cpp` (137) | As is. The MAC of en0 is taken from MT6897's NVRAM or eFuse |
| `bsd/dev/hakios_sta.c`, `sys/hakios_sta.h` (374) | As is. `hakios_sta_ops` is implemented on the `Mt6897WifiScan.cpp` side (power / scan / heard / join / leave / state / channels / address) |
| `bsd/dev/hakios_wpa.c` | Done (`device-tb375fc-17/package/HakiosWpa.c`) |
| `bsd/dev/hakios_net.c` (379) | Creating the ifnet, media, and the ioctl dispatch are used as is. Only the data path (TX / RX frames) is reconnected to MT6897's rings |

### 7.2 Changes to `hakios_apple80211.c` (about +80-120 lines)

- Add `char uuid[64]` (@0x154c) and padding to `struct apple80211_scan_request`, making the size 0x1590.
  - `set_scan` accepts a `req_len` of either 5456 or 5520.
  - copyin uses `min(req_len, sizeof)`.
  - The assert is set to the 21H461 value.
- Make `struct apple80211_scan_result` 1228 B and add `uuid[64]` @0x48c.
  - `give_network` returns `min(req_len, 1228)`.
  - The UUID is copied back from the caller's.
- Re-describe `apple80211_assoc` as 856 B. It does not read past the key.
- `case 13` also `give()`s an 8 B `{1, state}` in addition to `req_val`.
- Add 17, 6, and 51. Extend `type_name()` with the 17.7.11 name table (§2.4).
- Make the name strings (43 / 44) those of MT6897.

### 7.3 What is newly written (MT6897 side)

- Implementation of `hakios_sta_ops` (estimated 300-450 lines):
  - Scanning uses the existing 1192 B `SCAN_REQ_V2`. Results are accumulated in a BSS table.
  - Join is done with buntOS 0065's old-style station command, host-side Auth / Assoc, and 4-way (hakios_wpa).
  - Returns the state and the channel table.
- Data path (estimated 200-350 lines):
  - TX: attach a TXD on ring 0 and send.
  - RX: pass data frames up to the ifnet. The amount of work varies with whether header translation (HDR_TRANS) is used.
- Userland setup is the same as 16.5:
  - Jobs such as configd, mDNSResponder, and wifid.
  - Check whether wifid starts normally from launchd on 17.7.11.

### 7.4 Size estimate

- Reuse: about 1,650 lines (sta 374 + net 379 + apple80211 755 + WLAN 137).
- Changes: about 100 lines.
- New: about 500-800 lines.
- In total, the kernel-side diff is about 2,300-2,600 lines.

### 7.5 Unresolved risks

1. Whether wifid treats failures on the types added in 17 (117, 423, 479, 480 and so on) as fatal. Unconfirmed statically. Take the per-type tally on the first run.
2. Whether ScanAsync results are matched by UUID. Nothing beyond the arguments of `__addScanResultToList` has been read.
3. Whether the new ASSOCIATE fields (+463-, +580-) contain anything the driver must look at (for example SAE / 6 GHz / MLO flags). WPA3 is assumed to be refused, as in 16.5.
4. It is unknown whether the fix to return STATE through the buffer was also needed on 16.5 (the 16.5 IO80211 is not at hand). On 17 it reads as necessary.
5. Whether 17's configd / IPConfiguration / NetworkExtension carry DHCP and routing through to the end on a legacy-ifnet Wi-Fi (wifid's "failed to become routable interface").
6. How to obtain the MAC address from the Android side. The policy of not recording it is as in survey §9.
