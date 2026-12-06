# Survey of prior Wi-Fi and Bluetooth implementations (TB375FC / MT6897, iPadOS 17.7.11)

- Created: 2026-12-02
- Scope: survey only. No implementation, no writes to the device, no tests on the device.
- Input: the user's research memo (`Desktop\TB375FC  MT6897 の iPadOS 17.7.11 向け Wi‑Fi・Bluetooth 先行実装調査.md`). All claims in the memo were treated as "unconfirmed" until checked against the source.
- Policy: [DRIVER_POLICY.md](../../docs/DRIVER_POLICY.md) (prefer reuse; large own implementations only after approval).
- Device-specific values (MAC address, BT address, serial number, NVRAM contents) are not written in this document.

## 0. Conclusion (summary)

1. **Wi-Fi and BT on buntOS (the same TB375FC, mainline Linux 7.2) work on the real device. The memo's claim is correct.** However, the code is split under 2 kinds of license.
   - Wi-Fi is mt76's MT7921 plus an "SoC variant". The license is **BSD-3-Clause-Clear** (permissive).
   - The CONNSYS power code (`mtk-connsys.c`) and BT (`btmtkbeif.c`) are **GPL-2.0-only**.
2. **The claim "on HakiOS MT6768, Wi-Fi worked up to Settings, WPA2 and Safari" is correct. But it is not the public repository the memo names.**
   - The README of `0xBEEBAD/hakios-mt6768` (2026-10-28) says "no network yet".
   - What actually worked is the `mtk` branch of `oosexgang/hakios-xnu-kernel` and its successor **`oosexgang/xnu-kernel-mtk-helio`**. Both are iOS 16.5 (20F66), xnu-8796.
   - It is not a port of gen4m. It is an **own implementation (MIT / APSL-2.0)** written after reading gen4m.
   - BT reaches iOS 16.5's `bluetoothd` (PoweredOn, scanning, discoverable in Settings). Confirmation of pairing is not finished.
3. **The claim about `UniXNU/QcaBluetooth` is correct.** The target is iPadOS 27.0.1 (24A446, arm64e).
   - The binary patch to `bluetoothd` and the Type0 adapter are tailored to instruction positions in 24A446, so **they cannot be used as is on 17.7.11**.
   - The following 2 can be reused as they are.
     - The kernel-side UART.SK pipe (`qbt_transport.c`, APSL-2.0)
     - The BlueTool replacement (`BlueTool.c`, BSD-2-Clause-Patent)
4. **No prior example for 17.7.11 was found for either Wi-Fi or BT.** Only those for 16.5 / 16.7 (20H392) / 27 were found. The boundary with Apple's side (the shape of Apple80211 ioctls and events, the internals of `bluetoothd`) must be re-confirmed with the 17.7.11 IPSW.
5. **For the first step we recommend the read-only A0.**
   - Content: check whether LK loads the CONNSYS firmware into EMI also in our boot path. It only reads the manifest string in EMI and does not touch MMIO.
   - Reason: whether this holds changes the whole plan.

## 1. Pinned repositories (WSL UniXNU-Build `/root/stage2/wireless/`)

| Directory | Origin | Commit | Date | License (summary) |
|---|---|---|---|---|
| `buntos-TB375FC` | github.com/blackmallangcow/buntos-TB375FC | `cf2313506a231543ac47e3605404d862e78ac4ae` | 2026-12-01 | REUSE compliant. Kernel patches are mainly GPL-2.0-only. The mt76 patches are BSD-3-Clause-Clear. The desktop is GPL-3.0+ |
| `oosexgang_xnu-kernel-mtk-helio` | github.com/oosexgang/xnu-kernel-mtk-helio | `fa0e15fe6a991a0ec28157a934103c65b8f86038` | 2026-11-12 | The overlay derived from XNU is APSL-2.0, the rest MIT (NOTICE.md) |
| `oosexgang_hakios-xnu-kernel` (blobless) | github.com/oosexgang/hakios-xnu-kernel | `mtk` = `a962798418fa1ebaa06554a69955803860907c6b`, `common` = `d07af09f92ab284d73f00969803dbda04d59b796` | 2026-11-10 / 12-01 | The license shown on GitHub is None |
| `hakios-mtk-branch-a962798` | docs, xnu/files, userland and wifi taken out of the above `mtk` with git archive | same as above | | |
| `0xBEEBAD_hakios-mt6768` | github.com/0xBEEBAD/hakios-mt6768 | `93ea2507e99da629e78db73a7233ca08eadf2a1c` | 2026-10-28 | kernel/ is APSL-2.0, the rest MIT. An old snapshot |
| `QcaBluetooth` | github.com/UniXNU/QcaBluetooth | `a47409377c4f150fa8a92e5c6199a1c9bb376e2b` | 2026-11-28 | Per file (§5) |
| `Ath12kWifi` | github.com/UniXNU/Ath12kWifi | `61c3fac122ccfdc54c4adc70eae93c545918928c` | 2026-11-28 | **No LICENSE file.** Only 4 files with SPDX (GPL-2.0) |
| `Arxusion_AirportMtkWlan` | github.com/Arxusion/AirportMtkWlan | `55c1294a6b96ec6e4f6ef1f407912790daf2b40a` | 2026-12-01 | GPL-3.0 |
| `laobamac_SimpleMtkWlan` | github.com/laobamac/SimpleMtkWlan | `37ba676ad18273b7e622ec6db45afc25db238109` | 2026-06-27 | GPL-2.0 |

`oosexgang/xnu-kernel-mtk-helio` already exists at the same commit (fa0e15f) in `Desktop\HakiOS\third_party\hakios\xnu-kernel-mtk-helio` too.

Related repositories that were not cloned but whose existence was confirmed:

- `daimile2/renoir_xnu_bluethooth` @ `2b9d59c9` (BSD-3-Clause. BT for iOS 20H392's QCA6490. The origin of QcaBluetooth's transport)
- `billyham07/UniXNU-tb375fc` (pushed 2026-11-09. There is no wireless code. The memo said "not found", but it actually exists)
- `liimagination/UniXNU-tb375fc` (no wireless)
- `kquieter-debug/android_kernel_modules_tb375fc` (TB375FC's device modules. SPMI and BTIF are there, but gen4m and conninfra are not)
- The vendor's gen4m and conninfra for MT6897 are in the OnePlus Pad (`OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_mt6897`) and the OPPO Pad 3 (stated in the buntOS documents. GPL).

## 2. The memo's claims and the confirmation results

| # | Memo's claim | Verdict | Basis (file) |
|---|---|---|---|
| 1 | buntOS is soc7_0 + MT6637, and Wi-Fi is mt76-based | **Confirmed** | `docs/tb375fc/wifi-soc7_0.md` §1–2. Chip ID 0x7961. The A-die MT6637 was identified from the string `hal_phy/6637` in `connsys_wifi.img`. Patches 0059–0069 and 0254–0256 |
| 1 | 2.4 / 5 GHz, WPA2, 138 / 87 Mbit/s | **Confirmed** | Same, §1 and §7 (2026-11-04; the internet was reachable even at 5745 MHz 80 MHz) |
| 1 | WPA3 / MFP, about 360 Mbit/s | **Confirmed (with conditions)** | Patch 0256 (external contribution PR #8). 358–370 Mbit/s is the value on the contributor's device. On buntOS's own tablet only the safety of SAE and PMF was looked at, and speed was not measured |
| 1 | BT is BEIF, the EMI ring, WMT, HCI. AirPods and a BLE keyboard | **Confirmed** | Patches 0086 / 0088 / 0190, `bringup-checklist.md` §9.2. Off and on 7 times, up to 31 devices discovered, usable at the same time as Wi-Fi, recovers from sleep. AirPods paired and became the default output. The BLE keyboard's input arrived after `CONFIG_UHID` was added. Long A2DP and HFP were not looked at |
| 1 | Wi-Fi and BT share common parts. BT can go first | **Confirmed** | The checklist §9 "after stages 1 and 2 of 9.1, either may go first". 0088's "if BGF is powered off while Wi-Fi holds CONNSYS, it never comes back up" |
| 1 | Address table (0x18001000 consys, 0x18000000 wifi, 0x18800000 BT) | **Confirmed (with a note)** | This is how buntOS's mainline DT writes it. In the stock DT it is `consys@18000000` (`mediatek,mt6897-consys-atf`). See §3.2 |
| 2 | gen4m on HakiOS MT6768, Settings, WPA2, Internet, Safari | **Confirmed (but the place and the content differ)** | Not achieved in the public `0xBEEBAD/hakios-mt6768` ("no network yet"). It was achieved in `hakios-xnu-kernel`'s `mtk` (a962798). It is recorded in `docs/wifi-x6826b.md`. Run 450 WPA2, 453 HTTPS, and in 465 and 467 it connected from Settings and Safari displayed. The code is `redwood_mtkwifi.c`, and `mtk_wifi.c` in the successor. **Not a port of gen4m but an own implementation (MIT)** |
| 3 | QcaBluetooth connects non-Apple controllers to Apple's `bluetoothd` | **Confirmed** | README and `native-ios27.md`. iPadOS 27.0.1 (24A446), Xiaomi Pad 6S Pro. Pairing, reconnection, A2DP, AirPods and simultaneous use with Wi-Fi work. HFP and sleep were not looked at |
| 3 | Only the GENI UART layer needs to be swapped | **Only partly correct** | The hardware layer is indeed separated. But Type0 and the patcher depend on instruction positions in 24A446's `bluetoothd` (SHA-256 pinned). On 17.7.11 they would have to be redone |
| ref | AirportMtkWlan connects natively to IO80211Family / Skywalk | **Confirmed** | README. macOS 15.2+ / 26. Based on OpenBSD's `mwx(4)` and net80211, not mt76. GPL-3.0. Only for PCIe MT7921 / MT7922 |
| ref | SimpleMtkWlan presents itself as Ethernet | **Confirmed** | README. GPL-2.0 |
| ref | UniXNU Ath12kWifi | **Confirmed (with a note)** | Runs Linux v7.0.14's mac80211 / cfg80211 and wpa_supplicant 2.12 on XNU. For 24A446. **There is no LICENSE, so the code cannot be reused** |
| — | billyham07/UniXNU-tb375fc does not exist | **Wrong** | It exists (there is no wireless code) |

## 3. buntOS: the correspondence table for MT6897 CONNSYS

### 3.1 LK loads the firmware into EMI (the most important fact)

- buntOS document §3: MT6897's gen4m is built with `CFG_WLAN_LK_FWDL_SUPPORT=1`.
  - LK loads the `connsys_wifi` and `connsys_bt` partitions into EMI and writes the DT's `emi-addr` and `memory-region`.
  - The kernel only reads the EMI manifest (+0xB00024) and sends the start command (INIT 0x42).
  - The BT version is at EMI+0xB48024.
- LK loads them only when the DT **has all** of the 4 nodes `consys`, `wifi`, `gps` and `connscp` (the explanation of patch 0056).
- **What was confirmed on our tablet** (`~/hakios/device-images/live-fdt.dtb`, LK's final FDT at Android boot, analyzed read-only):
  - `consys@18000000`'s `emi-addr` is 0x8cc00000. `mblock-37-consys_emi_reserved` is 0xd00000 bytes from 0x8cc00000, no-map.
  - `gps`'s `emi-addr` is 0x8d800000.
  - `wifi`'s `memory-region` is `mblock-38-shared-dma-pool_wifi-reserve-memory_dma`. 0x1400000 bytes (20 MiB) from 0x8d900000.
- **Our UEFI already marks these 2 ranges as Reserved.**
  - Location: `Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c:152-153`
  - Content: "CONNSYS EMI" 0x8CC00000/0xD00000, "WiFi Reserve" 0x8D900000/0x1400000.
- **Unconfirmed**:
  - Whether LK loads the firmware at the same address also in our boot path (LK → loader → UEFI → DarwinBoot → XNU). The stock DTB comes from vendor_boot, so it should, but this was not checked.
  - Whether the address changes from boot to boot.
  - The DT passed to XNU has no `emi-addr` (our board DTS is minimal). The address must be held as a fixed value or passed from LK's FDT.
  - → A0 in §7 is what confirms this.
- Contents of the backup (confirmed read-only):
  - `connsys_wifi_a`: MTK header, payload 1,622,904 B, build `t-neptune-main-soc7_0-2104-PONSOT_SOC7_0_E1_ASIC-20250313133502`
  - `connsys_bt_a`: payload 763,804 B, the same build
  - `connsys_gnss_a`: payload 523,368 B
  - a and b have the same contents.
  - What buntOS read was TB373FU's 20250320 build, which differs slightly in build from our unit.

### 3.2 Power and clocks: conninfra (patch 0057, `drivers/soc/mediatek/mtk-connsys.c`, GPL-2.0-only, 655 lines)

The stock DT is `mediatek,mt6897-consys-atf`, and most of the power-on procedure is left to TF-A. The SIP is `MTK_SIP_SMC_CMD(0x534)` (= 0xC2000534).

| Stage | Function | Content |
|---|---|---|
| Clock type | `mtk_connsys_clock_type` | Decide whether it is a 26 MHz or 52 MHz co-clock from bit0 of 0x7f4 of MT6685's DCXO (SPMI) |
| TF-A initialization (once per boot) | `mtk_connsys_first_power_on` | SIP op 0 `INIT_ATF_DATA` (a3 = clock type) |
| Core rails | `mtk_connsys_core_rails_on` | MT6363's VRFIO18 (1.7 V, SW_OP_EN 0x1bd4) and VCN13 (1.35 V, 0x1d16) |
| Pads | `mtk_connsys_pads` | Set GPIO192–202 to the CONN function (`conn_pins_on`, GPIO194 = CONN_HRST_B). Remove the pull of bit1 and bit3 of IOCFG_RT 0x11b20000+0xd0 |
| CONN power domain | pm_runtime (scpsys `MT6897_POWER_DOMAIN_CONN`, patch 0054) | The power domain's bus protection |
| SIP procedure | same as above | op 10 POLLING_CHIPID → 70 EMI_SET_REMAPPING_REG → 11 D_DIE_CFG → 12 SPI_MASTER_CFG → 13 A_DIE_CFG (a1 returns the A-die version) → 14 AFE_SW_PATCH → 15 AFE_WBG_CAL → 16 SUBSYS_PLL_INITIAL → 24 SUBSYS_STATUS_UPDATE → 17 LOW_POWER_SETTING |
| RF rails | `mtk_connsys_rf_rails_on` | MT6368's VCN33_1 (0x1cc7), VCN33_2 (0x1cd5), VANT18 (0x1c2a) |
| Adding and removing a second radio | `mtk_connsys_add_radio`, `mtk_connsys_power_off` | 18 CONNINFRA_WAKEUP → 13 / 24 / 12 / 17 → 19 CONNINFRA_SLEEP. Managed with a per-radio bit (refcount) |

- **What we lack**: SPMI (PMIF) and access to MT6363 / MT6368 / MT6685. The current device repo (`package/`, `drivers/`) has no SPMI driver. It is a prerequisite of A.
- Reuse candidates (all GPL, for reference):
  - buntOS's 0002 / 0003 / 0016 (upstream's spmi-mtk-pmif and MT6363's mfd)
  - `kquieter-debug`'s `spmi-mtk-pmif.c`

### 3.3 Wi-Fi (mt76 mt7921's SoC variant, patch 0060 and others, BSD-3-Clause-Clear)

| Item | Value / function in buntOS |
|---|---|
| MMIO | `wifi@18000000`, 7 MiB (`MT_SOC_BUS_BASE`, `MT_SOC_BUS_SIZE`) and INFRA 0x10001000. The AXI translation table is 0x7c000000→+0, 0x830c0000→+0x400000 (`mt7921_soc_reg_addr`, a `fixed_map`-type table) |
| WF power | `mt7921_soc_wf_power_on`: WFSYS_ON_TOP_PWR_CTL 0x18000010 (key 0x5746, bit7), CPU_SW_RST_B 0x18000120, SEMA 0x18000158, sleep protection 0x18001440 / 0x18001444, wait for ROM completion with MONFLG 0x18060b10 == 0x1d1e, WF IP version 0x184b0010 == 0x02040200 |
| WFDMA | WFDMA0 is at +0x24000. Rings: TX data 0, TX MCU 15, FWDL 16, RX data 0, events 2, TX free 3 (different from upstream's mt7921) |
| IRQ | GIC SPI 889 (INTID 921). The stock DT also has a second one, 613 |
| DMA | The bus master can reach only the 20 MiB no-map region (0x8d900000) that LK opened in the MPU. So everything is bounced (`soc_dma.c`, `mt7921_soc_dma_*`) |
| Firmware start | `mt7921_soc_load_firmware`: read the manifest (EMI+0xB00024) → time sync (INIT 0x09) → PHY action (INIT 0x08: FEM, NVRAM tags 7 / 8 / 21 / 9) → start with INIT 0x42. No download |
| Calibration data | `mt7921_soc_nvram_load`, `mt7921_soc_set_nvram`: send nvdata's `APCFG/APRDEB/WIFI` split by tag with CMD 0x48 (1,500 B each). The MAC is also taken from here |
| Commands | Legacy CE only (it does not answer uni cmds). 0x11 interface, 0x12 BSS (116 B), 0x13 STA (200 B), 0x07 key (64 B), 0x1c channel (24 B), 0x28 DBDC (36 B). A scan (0x03) is ignored unless it has the 1192 B form (0063). The channel table is the old format (0062) |
| Coexistence | PTA: COEX_0_SET 0x18012064 = 0x01010101, COEX_1_SET 0x18012074 = 0x101 |
| Monitoring and reset | 0066 / 0067 / 0069 / 0254 / 0255 (restart when TX and RX stall; reconnect after a reset takes about 9 s) |
| Out of scope | AP, P2P, monitor, sched scan, WoWLAN, power saving (dropped because they are uni commands) |

### 3.4 Bluetooth (`btmtkbeif.c`, patches 0086 / 0088 / 0190, GPL-2.0-only, 1547+ lines)

| Item | Value / function |
|---|---|
| MMIO | `bluetooth@18800000`. bgf 0x18800000+0x21000 and conn 0x18000000+0x80000 |
| IRQ | sw is SPI 614 (INTID 646), bus-hang is SPI 891 (INTID 923). The stock DT also has 892 |
| BGF power | `btmtkbeif_mcu_power_on`: CONN_RGU_BGF_PWR_CTL +0x20 (key 0x4254, bit7), OFF_PWR_ACK +0x424, BT_FUNC_EN +0x1208, sleep protection +0x1450 / +0x1460, EMI_CTL_BT +0x11118, ROM_DONE 0x1d1e, IP versions BGF 0x02080000 / CONN 0x02050400 |
| driver own / fw own | CONN_CSR_BGF_LPCTL +0x60030 (`btmtkbeif_driver_own` / `_fw_own`) |
| BEIF ring | EMI+0xBA0000, 32 KiB. The header has key 0x55665566, version 0, host / fw control (push and pop), H2C and C2H buffers of about 16 KB each, and guard 0xdeadbeef. The doorbell and SW IRQ are CONN_BGF_SW_IRQ_STATUS +0x3f010 |
| WMT | The same shape as btmtk (0xFC6F). `btmtkbeif_wmt_sync`, `btmtkbeif_func_ctrl` (function on), `btmtkbeif_log_calibration` |
| BT address | Passed from the DT, or `HCI_QUIRK_USE_BDADDR_PROPERTY`. buntOS makes an address the first time and keeps it in a file. BT does not need nvdata |
| Known pitfall | If BGF is powered off while Wi-Fi is running, re-power-on fails (0088). So the MCU is not stopped. It is not handed to fw own even on system sleep (0190) |

### 3.5 Cross-check with the stock DT (`third_party/mt6897/decoded/TB375FC_dtb.dts`)

- `bt@18000000` (`mediatek,bt`)
  - reg: 0x18000000, 0x18001000, 0x18051000, 0x18060000, 0x18800000, 0x18812000, 0x10001000 (0x1000 each)
  - IRQ: SPI 892 / 614 / 891
- `wifi@18000000` (`mediatek,wifi`)
  - reg: 0x700000
  - IRQ: SPI 889 / 613
  - emi-size 0x1400000
- `consys@18000000` (`mt6897-consys-atf`)
  - reg: about 25 windows (0x10001000, 0x10005000, 0x11ec0000, 0x18000000 to 0x18070000, 0x1c001000, 0x1c00a000 and so on)
  - emi-size 0xc00000 (ro 0x680000, rw 0x480000, bt 0x2e0000, gps 0xa0000, wifi 0x300000)
- buntOS's values agree with this.
- **Our `dts/tb375fc.dts` and `soc/mt6897/dts/mt6897.dtsi` have no CONNSYS-related nodes** (the GIC is 0x0c400000, GICv3). Nodes will be added when going to B or D. It is a DTS change, so it is subject to review.

## 4. XNU side: how HakiOS MT6768 and QcaBluetooth are integrated

### 4.1 Wi-Fi (xnu-kernel-mtk-helio fa0e15f, `kernel/overlay/`)

| Layer | File (lines) | Content |
|---|---|---|
| Radio boundary | `bsd/sys/hakios_sta.h`, `bsd/dev/hakios_sta.c` (374) | `struct hakios_sta_ops {power, scan, heard, join, leave, state, channels, address}`. Calls to the radio are serialized in a single thread |
| Frames and ifnet | `bsd/dev/hakios_net.c` (379), `hakios_net.h` | Creates en0 with `ifnet_allocate_extended`. Routes unknown ioctls to apple80211 |
| Apple80211 | `bsd/dev/hakios_apple80211.c` (755) | Answers `SIOCGA80211` / `SIOCSA80211` (`struct apple80211req`) in the kernel. Events are kern_event class 6, subclass 1. ASSOCIATE (20) and ASSOCIATE_RESULT (21). The shape was matched by reverse-engineering 16.5's IO80211.framework |
| IORegistry | `iokit/Kernel/HakiosWLAN.cpp` (137) | An `IO80211Controller` and an `IONetworkInterface` (`IO80211InterfaceRole=Infrastructure`) that hold only attributes. No user client is exposed, so the framework goes "Falling back to IOCTL path" |
| WPA2 | `bsd/dev/hakios_wpa.c` (528) | Handles the 4-way and the group key on the host. SAE (WPA3) is refused with an explicit name |
| Hardware | `bsd/dev/mtk_wifi.c` (1918), `mtk_connsys.c` (2340) | MT6768's CONNAC1 (soc1_0). The host downloads the firmware. WMT is BTIF and STP. **Not usable for MT6897** |
| Userland | Jobs for `com.apple.configd`, `mDNSResponder`, `trustd`, `securityd`, `nsurlsessiond` and `CFNetworkAgent` (`WIFID=1`). `wifipw_test` (with entitlements) | |

- Point of interest: MT6768's mtk_wifi.c also uses the **same family of gen4m legacy commands** that buntOS uses on soc7_0.
  - In common: SET_BSS_INFO, UPDATE_STA_RECORD, CH_PRIVILEGE, ADD_REMOVE_KEY, a 64 B WIFI_CMD header, the host sending Auth / Assoc frames, the 4-way on the host.
  - Different: structure lengths, ring numbers, the firmware start.
  - So the minimal path is to **reuse the upper half (sta / net / apple80211 / wpa / WLAN) and rewrite the lower half for soc7_0**.

### 4.2 Bluetooth

| | HakiOS MT6768 (iOS 16.5) | QcaBluetooth (iPadOS 27.0.1) |
|---|---|---|
| Kernel transport | `mtk_btsk.c` (325, MIT): kern_control `com.apple.uart.sk.bluetooth` and a Skywalk kernel pipe (the same construction as `nx_kpipe_loopback.c`). `bluetoothd`'s H4BC transport | `qbt_transport.c` (APSL-2.0, derived from renoir): the same UART.SK kpipe. Has backpressure and power requests |
| IORegistry | `HakiosBluetooth.cpp` (77): service "bluetooth" and `local-mac-address` (Wi-Fi's MAC + 1) | `/arm-io/bluetooth` and IOService "bluetooth". transport encoding 1, speed 3200000, `local-mac-address` |
| BlueTool | Injects into `bluetoothd` (libredwood) and imitates `com.apple.BlueTool` | `userland/BlueTool.c` (BSD-2-Clause-Patent): answers XPC with the original Mach service name and reads the sysctl `kern.qbt_power_on` |
| Handling of `bluetoothd` | Hooks with hard-coded 16.5 offsets (the response to Broadcom's VSC, the foreground check). The kernel side's `bt_quirks` rewrites responses | `patch-ios27.py` (24A446's SHA-256 pinned) and `QcaBTType0.dylib` (the Type0 capability table) |
| Signing and trust | launchd panics when it execs a non-platform binary. So it was run inside the same process | Re-signed with the original identifier and entitlements, and a trust module is appended |

- **Our kernel (xnu-10063.141.1, DEVELOPMENT_ARM64_BCM2837) has the necessary KPIs**: `ctl_register`, `kern_nexus_controller_create`, `kern_nexus_controller_register_provider`, `kern_channel_slot_attach_packet`, `ifnet_allocate_extended` (confirmed with `llvm-nm`).
- We already have the mechanism of the trust cache's owner module (`[payload]` of `board.toml`, gpu-owner-trust). A re-signed BlueTool and `bluetoothd` can also be handled by this mechanism.

### 4.3 Differences between iPadOS 17.7.11 and the prior examples (all unconfirmed)

1. **Apple80211**:
   - Does 17.7.11's IO80211.framework also keep the "IOCTL path when there is no user client"?
   - Are `apple80211req`, the event numbers and the shape of ASSOCIATE_RESULT the same as in 16.5? In 27 there is a separate 540 B asynchronous result (Ath12kWifi's README).
   - It must be confirmed with 17.7.11's dyld cache. No unpacked IPSW was found on the PC or in WSL, so it could not be confirmed this time.
2. **Around wifid**: whether the jobs for configd, mDNSResponder, trustd and securityd run on the 17 root. The keychain on the Data partition.
3. **`bluetoothd`**:
   - The H4BC transport and the name `com.apple.uart.sk.bluetooth` exist in both 16.5 and 27, so they likely exist in 17 too (an estimate).
   - The controller type 0 path, the handling of VSCs and the place of the foreground check must be re-analyzed on the 17.7.11 binary.
4. **Architecture**: we use the arm64 profile (no PAC). QcaBluetooth's patcher assumes arm64e PAC.
5. **Kernel version difference**: between xnu-8796 (16.5) and xnu-10063 (17), the Skywalk kpipe API may differ. The symbols exist, but the signatures have not yet been compared.

## 5. License table (a proposed boundary; the decision is the user's)

| Source | File | SPDX | Proposed use |
|---|---|---|---|
| buntOS | `mt7921/soc.c`, `soc.h`, `soc_dma.c`, `soc_mcu.c`, `soc_main.c` (0060 / 0065) and the diffs of 0059–0069, 0254–0256 | BSD-3-Clause-Clear (overridden in REUSE.toml) | **Permissive.** May be ported into the APSL / BSD tree if the notice is kept. Can also be read as a specification. No explicit patent grant |
| buntOS | `drivers/soc/mediatek/mtk-connsys.c`, `.h` (0057) | GPL-2.0-only | **Reference (specification) only.** Record the SIP numbers, order and registers as facts, and write the code ourselves |
| buntOS | `drivers/bluetooth/btmtkbeif.c` (0086 / 0088 / 0190) | GPL-2.0-only | Same as above |
| buntOS | dt-bindings (0056 / 0058 / 0085), DTS | GPL-2.0-only OR BSD-2-Clause | May be used by choosing BSD-2-Clause |
| buntOS | docs | CC-BY-SA-4.0 | Quote with attribution. Translating and republishing brings the share-alike terms |
| buntOS | `bsp/.../firmware/manifest.tsv`, `bluetooth-up` | GPL-3.0-or-later | Reference only |
| xnu-kernel-mtk-helio | `hakios_sta`, `net`, `apple80211`, `wpa`, `HakiosWLAN`, `mtk_btsk`, `HakiosBluetooth` | NOTICE: the XNU-derived is APSL-2.0, the rest MIT. **No per-file SPDX** | First reuse candidate. For each file, check APSL or MIT in the NOTICE and at the top of the file, and write it in PROVENANCE |
| QcaBluetooth | `src/qbt_transport.c` | APSL-2.0 (derived from renoir, has `.license`) | May be put in the XNU tree |
| QcaBluetooth | `include/qbt_transport.h`, `qbt.h`, `src/qbt_tty.c`, `userland/BlueTool.c`, `tools/*.py` | BSD-2-Clause-Patent | May be reused (the same license as our device repo) |
| QcaBluetooth | `userland/Type0.c` | BSD-3-Clause | The structure can be reused. The offsets must be redone |
| QcaBluetooth | `src/qbt_core.c`, `qbt_geni.c`, `qbt_linux.c`, `shim/*`, `qbt_geni.h` | GPL-2.0-only | Not used (Qualcomm only) |
| Ath12kWifi | Almost everything | **Unknown (no LICENSE)** | Read only until it can be confirmed |
| AirportMtkWlan / SimpleMtkWlan | Everything | GPL-3.0 / GPL-2.0 | Design reference only |
| Vendor gen4m, conninfra, bt (OnePlus / OPPO / Motorola / MiCode) | | GPL-2.0 | Reference only |
| MediaTek and Lenovo firmware, NVRAM | | Proprietary | Never leaves the device. Not put in Git or in any published artifact |

**Proposals for the boundary (the user's decision is needed)**:
- Option 1: treat GPL code as "reference for specification and verification", and build the XNU side from only MIT / APSL / BSD-3-Clause-Clear / BSD-2-Clause-Patent. Recommended.
- Option 2: put GPL files (btmtkbeif and so on) directly into the XNU tree. The distribution conditions may extend to the whole tree.

## 6. Firmware and calibration data

| What | Where | Size | Needed? |
|---|---|---|---|
| The Wi-Fi and BT firmware proper | `connsys_wifi_a`, `connsys_bt_a` partitions → LK loads into EMI | 1,622,904 B / 763,804 B (payload) | **We do nothing** (left to LK). We do not touch the partitions |
| GNSS | `connsys_gnss_a` | 523,368 B | Not needed (LK needs the `gps` node in order to divide up EMI) |
| Wi-Fi NVRAM (calibration values and MAC) | nvdata (ext4) `/APCFG/APRDEB/WIFI` | **6,146 B** (existence confirmed in the 2026-11-28 backup, contents not looked at) | **Required for D.** Differs per device. At run time, read nvdata read-only, or copy it locally into Data |
| `WIFI_CUSTOM` | same as above | 6 B | Optional |
| `BT_Addr` | same as above | 2,416 B | Optional (in MT6768's style, Wi-Fi's MAC + 1 is enough) |
| `/vendor/firmware/soc7_0_ram_{bt,mcu}_{1,1a,1b}_1_hdr.bin` | vendor | Not obtained (no adb) | Not needed on the LK path. A fallback if LK is not used |
| `BT_FW.cfg`, `wifi.cfg`, `conninfra.cfg`, `txpowerctrl.cfg`, `connfem.cfg` | vendor | Not obtained | For checking the FEM and transmit power (W5) |
| Vendor modules | `/vendor/lib/modules` | Not obtained | Names (from LineageOS's device tree): `wlan_drv_gen4m_6897.ko`, `wmt_chrdev_wifi_connac2.ko`, `conninfra.ko`, `connfem.ko`, `connadp.ko`, `connscp.ko`, `bt_drv_6897.ko`, `gps_*`, `fmradio_drv_connac2x.ko`. Used as material for disassembly |

- props (from LineageOS's device tree): `ro.vendor.wlan.gen=gen4m_6897`, `persist.vendor.connsys.fm_chipid=connac2x`.
- We were meant to read `ro.hardware.wlan.chip` and `vendor.connsys.wifi.adie.chipid` on the device.

**The device information in §4 (adb) could not be obtained this time**: `adb devices` was empty (the tablet is under test or not connected). The commands in §9 will be run, read-only, the next time it is booted into Android.

## 7. Staged plan (no implementation yet)

| Stage | Content | Reuse source | What we write ourselves (estimate) | Approval |
|---|---|---|---|---|
| **A0** | A read-only check. From XNU (or UEFI), read the manifest at EMI 0x8CC00000+0xB00024 and the BT version string at +0xB48024. Also read the BEIF header (+0xBA0000). **Do not touch MMIO** (touching it while WF is powered off hangs the bus) | buntOS documents (facts) | 30–60 lines (payload only) | Not needed (a read-only check). Running on the device follows the existing operating rules |
| A1 | Minimal SPMI (PMIF) reads and writes, and access to MT6363 / MT6368 / MT6685 | upstream's `spmi-mtk-pmif` (GPL, reference), buntOS 0002 / 0016 | 300–500 lines | **Approval required** (a new own driver) |
| A | `Mt6897ConnInfra`: the SIP 0xC2000534 procedure, rails, pads, the CONN domain, per-radio reference counts, the EMI address (fixed value or LK's FDT) | buntOS 0057 (GPL, as specification), 0054 (domain) | 600–900 lines | **Approval required** (read GPL as specification and write our own) |
| B | BT: BGF power, the BEIF ring, IRQ 614 / 891, WMT function on, HCI Reset up to Read_Local_Version | buntOS btmtkbeif (GPL, as specification), the HCI part of MT6768's `mtk_connsys.c` (MIT, structure) | 900–1,300 lines | **Approval required** |
| C | The bridge to `bluetoothd`: the UART.SK kpipe, the "bluetooth" service, the BlueTool replacement, type0 / VSC handling for 17.7.11's `bluetoothd` | `qbt_transport.c` (APSL) or `mtk_btsk.c` (MIT), `BlueTool.c` (BSD-2-Clause-Patent), `HakiosBluetooth.cpp` | 200–400 lines of kpipe and IOService glue. **Analysis and patching of 17.7.11's `bluetoothd` are separately needed** (scale unknown) | **Approval required** (patches to Apple binaries, additions to the trust cache, a compatibility layer) |
| D | Wi-Fi: the soc7_0 bus (7 MiB map), DMA rings inside the 20 MiB window, WF power, INIT 0x09 / 0x08 / 0x42, NVRAM (CMD 0x48), legacy commands (structure lengths to match buntOS), scan, Auth / Assoc, keys, data | buntOS mt76 soc (BSD-3-Clause-Clear, may be ported), MT6768's `mtk_wifi.c` (MIT, structure) | 1,500–2,500 lines (rebuilding the lower half) | **Approval required** (a large own implementation) |
| E | Apple80211 front: move `hakios_sta`, `net`, `apple80211`, `wpa` and `HakiosWLAN`. Confirm 17.7.11's ABI | xnu-kernel-mtk-helio (MIT / APSL) | Fixing ABI differences (scale unknown. If there are no differences, 100–300 lines) | **Approval required** (bringing in an Apple80211 compatibility layer. A target explicitly named in the policy) |
| F | Coexistence: PTA, not powering off BGF, making a Wi-Fi reset and BT coexist, sleep | buntOS 0061 / 0088 / 0190 | Small | Included in the approvals of B and D |
| G | WPA3 / SAE, A2DP, HFP, AWDL | `hakios_wpa` does not do SAE. buntOS leaves it to wpa_supplicant | Undecided | Obtain separate approval |

There is also an alternative path (D-b). Running mt76 and mac80211 / cfg80211 on a Linux shim, of the Ath12kWifi type, or using hakios-xnu-kernel `main`'s `wifi/lx` (LinuxKPI). But mac80211 is GPL-2.0 and Ath12kWifi has no license, so the license problem is large. The line counts above would be smaller, but we do not recommend it.

Ordering: A0 → A1 → A → (B → C) and (D → E) in parallel → F. BT needs neither nvdata nor the 20 MiB DMA window, so it is light as a first functional test (and has a track record in buntOS).

## 8. Risks and open items

1. Whether LK loads the firmware in our boot path too (to be confirmed with A0). If it does not, everything about handling the firmware changes. It would become a path of reading the partitions and loading them into EMI ourselves. But whether TF-A would accept that is unknown.
2. TF-A's SIP `INIT_ATF_DATA` can be called only once per boot (buntOS's note). What happens the second time is unknown. When trying an XNU payload repeatedly, make it once for each boot.
3. Touching the WF / BGF / WFDMA registers while the CONN domain is down hangs the bus (the explanation of buntOS 0060). Whether this falls within the range of the watchdog's automatic recovery is unconfirmed.
4. Handling of the PMIC rails: buntOS keeps them "in normal mode and always on while the radio is on", and does not think about standby power.
5. The ABI of 17.7.11's Apple80211, wifid and `bluetoothd` (§4.3). We have no unpacked IPSW at hand, so it could not be confirmed this time.
6. `bluetoothd` assumes Broadcom's VSCs (the struggle in HakiOS runs 650–670). The same work is needed on 17.7.11.
7. Licenses: the per-file APSL / MIT distinction of xnu-kernel-mtk-helio, Ath12kWifi having no license, and BSD-3-Clause-Clear having no patent grant.
8. The long Wi-Fi stalls (buntOS 0069 / 0254 / 0255) have an unknown cause on the firmware side. We also need to have monitoring and reset.
9. FEM (connfem) and the regulatory domain: issues remain in buntOS too (regulatory is `00`).
10. Protecting NVRAM and the MAC: never put them in Git, logs, or published artifacts.

## 9. What to read the next time it is booted into Android (read only. Do not record the MAC and BT address)

```sh
adb shell getprop ro.hardware.wlan.chip
adb shell getprop ro.vendor.wlan.gen
adb shell getprop vendor.connsys.wifi.adie.chipid
adb shell getprop vendor.connsys.bt_fw_ver
adb shell "/debug_ramdisk/su -c 'ls -l /vendor/firmware' | grep -Ei 'soc7_0|wifi|wlan|conn|bt|fem|txpower'"
adb shell "ls -l /vendor/lib/modules | grep -Ei 'wlan|conn|bt|wmt|fem'"
adb shell "/debug_ramdisk/su -c 'cat /proc/modules' | grep -Ei 'wlan|conn|bt|wmt|fem'"
adb shell "/debug_ramdisk/su -c dmesg | grep -Ei 'soc7_0|conninfra|gen4m|mt6637|FemInfo|wlan.*nvram|btmtk|bt_drv'"
```

Mask the MAC and BT address before recording `dmesg`.
