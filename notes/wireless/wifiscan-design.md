# MT6897 Wi-Fi stage C: event matching, station basics, one scan (`hwf` v109, draft)

Status: draft for review (reviewer first). Not built, not run. Code: `Mt6897WifiScan.cpp` — the successor of
`Mt6897WifiFw.cpp` v108f (copied, then changed; same entry point `mt6897_wifi_fw_start()`, so `Mt6897ConnsysProbe` needs no
change). In the build it **replaces** `Mt6897WifiFw.cpp` (both define the same symbols). Everything from v108f is unchanged
except the event matcher, the CAP log, a drain in NVR, the new steps and the teardown.

Sources: buntOS `0062` (channel domain, old form), `0063` (1192-byte scan request), `0065` (legacy station commands: DBDC 0x28,
RX filter 0x0a, BSS activate 0x11; event routing `mt7921_soc_queue_rx_skb` :153-179), `0061`/`0066` (scheduler), buntOS
`docs/tb375fc/bringup-checklist.md:1114-1126` (what each command does on the device when the interface comes up and scans);
mainline mt76 in tb375fc-linux (`mt76_connac_mcu.c` hw_scan :1752-1857, cancel :1858-1880, set_mac_enable :173-187,
`mt76_connac_mcu.h` scan struct :1520-1586 and ids :1336-1350, `mt76_connac2_mac.h` RXD bits :185-299, `mt7921/mac.c`
fill_rx :171-400, `mt7921/mcu.c` rx_event :350-382); vendor gen4m soc7_0 headers in the same tree
(`include/wsys_cmd_handler_fw.h:175-541` command/event ids, `include/nic_cmd_event.h:999-1029` NIC capability tags,
`include/nic_init_cmd_event.h:158` INIT CMD_RESULT).

## 1. What the v108g log shows, and the fix

- ROM answers carried eid 0x01 (time sync, firmware start: `INIT_EVENT_ID_CMD_RESULT`) and eid 0x05 (PHY action).
- After CE 0x8a (seq 4) five events "eid 07 seq 0..4, len 40" came. **eid 0x07 is `EVENT_ID_SLEEPY_INFO`**, an unsolicited
  periodic event (mainline calls the same number `MCU_EVENT_LP_INFO` and routes it to the unsolicited path, mt7921/mcu.c:377).
  Its seq field is the firmware's own counter. The v108 matcher compared seq only, so it took "eid 07 seq 4" as the answer and
  parsed 4 bytes ("1 elements") — wrong.
- The real answer to CE 0x8a (`CMD_ID_GET_NIC_CAPABILITY_V2`) is **eid 0xEC `EVENT_ID_NIC_CAPABILITY_V2`**; it was most likely
  among the ~22 events left unread (ring 2 dma_idx 0x1e vs our tail 8 at the end).
- Fix: `mcu_wait(expectEid, seq, ...)` matches **event id and seq**. Expected ids: INIT 0x09/0x42 → 0x01, INIT 0x08 → 0x05,
  CE 0x8a → 0xEC, CE 0x28 → 0x78 (`EVENT_ID_DBDC_SWITCH_DONE`, checklist :1122 "0x28 answers with eid 78"), EXT → 0xED.
  Unsolicited ids (0x07, 0x0d SCAN_DONE, 0x0a/0x0b BA, 0x10 ROC, 0x13, 0x27 DEBUG_MSG, 0x96, 0xF0) never match; each is
  logged the first 3 times and counted.
- Packets are classified as mt76/buntOS do: RXD0 `PKT_TYPE` [31:27], `PKT_FLAG` [19:16]: type 7 with flag ≠ 1 = event;
  type 2, 8, and type 7 with flag 1 = an 802.11 frame (0065:159-164). Frames may come on either ring and go to the scan tally.
- NIC capability: `{u16 n_element, rsv[2]}` then `{u32 tag, u32 len, body}`; logged: tag number + name + length. Body bytes
  only for 5 hw-version, 6 sw-version, 0x14 a-die version (8 bytes each). **Tag 7 (mac-addr) is never printed.**
- NVR: after each CE 0x48 piece the rings are drained for 5 ms, so the event ring cannot fill up behind the pieces.

## 2. Station basics before a scan (vendor/buntOS order)

buntOS (interface up through mac80211, checklist :1116-1124) sends: EXT 0x46 MAC_INIT_CTRL, CE 0x0f domain, EXT 0x4e
SET_RX_PATH, CE 0x5d/0xc0 power, EXT 0x05 radio, CE 0x11 interface, CE 0x28 DBDC off, CE 0x1d EDCA, CE 0x0a RX filter,
EXT 0x08 channel switch; then CE 0x03 scan. Several of these are mt76-only and "not in the vendor table" (0x46; 0x4e is a
different command in the vendor header). The vendor driver brings a station up with DBDC, BSS activate, domain, RX filter,
scan. This stage uses that vendor subset, with the mt76-only MAC enable as an opt-in fallback:

| Bit | Step | Command | Payload (source) | Answer |
|---|---|---|---|---|
| 0x200 | MODE | CE 0x28 DBDC off | 36 B `{enable 0, wmm 0, upd 0, rsv, version 1, aa 0, len 36, rsv[28]}` (0065:942-960) | eid 0x78, waited ≤1 s, not fatal |
| 0x200 | MODE | CE 0x0a RX filter | `{le32 0x0d (directed, all multicast, broadcast), rsv[64]}` (0065:466-489, 969-980) | none |
| 0x400 | BSS | CE 0x11 BSS activate | 12 B `{bss 0, active 1, net_type 0, omac 0, MAC[6], bmc_wcid 19, link 0}` (0065:1219-1243); MAC = NVRAM +4, never logged | none |
| 0x2000 | (DOM) | EXT 0x46 MAC_INIT_CTRL | `{enable 1, band 0, rsv[2]}` (mt76_connac_mcu.c:173-187) — only if set | eid 0xED, ≤3 s |
| 0x800 | DOM | CE 0x0f ×2 channel domain | 64 B old form (0062:103-231), country "00"; passive set {81:12-13, 115:36-48, 125:149-165}, then all {81:1-13, 115:36-48, 125:149-165}; bw 2g 20/40, 5g 20/40/80 | none |
| 0x1000 | SCAN | CE 0x03 scan | 1192 B (§3) | none; then SCAN_DONE eid 0x0d unsolicited |

No DFS channels (52-144) are listed anywhere, and nothing transmits unless ACTIVE (0x4000) is set.

## 3. Scan request (CE 0x03, 1192 bytes)

`struct mt76_connac_hw_scan_req` (1186 B, packed) filled like `mt76_connac_mcu_hw_scan` for a connac2 chip, then the 0063
fixup (6 zero bytes appended; `bssid` and `random_mac` moved 2 bytes later; the vendor struct has 2 bytes of padding there):
+0 seq_num 1 (| band 0 << 7), +1 bss_idx 0, +2 scan_type 0 passive (1 if ACTIVE), +3 ssid_type BIT0 wildcard, +4 ssids_num 0,
+5 probe_req_num 0 (2 if ACTIVE), +6 scan_func BIT5 SPLIT_SCAN, +7 version 1, +8 ssids[4] 0, +152 probe_delay 0, +154 dwell 0,
+156 timeout 0 (connac2: duration 0 = firmware default), +158 channel_type 4 (list), +159 channels_num 22, +160 channels
{band, ch}: 1/1..1/13, 2/36, 2/40, 2/44, 2/48, 2/149, 2/153, 2/157, 2/161, 2/165; +224 ies_len 0; ext fields 0;
**+1112 bssid ff:ff:ff:ff:ff:ff** (1110 before the fixup), +1118 random_mac 0, +1185 ssid_type_ext 0. Not waited for
(buntOS: "does not wait; without the end event 0x0d the scan never ends", checklist :1124).

## 4. Results

Polling for up to 10 s, or until 500 ms after SCAN_DONE (eid 0x0d; its first 8 payload bytes are logged). Every frame on
rings 0 and 2 is parsed like `mt7921_mac_fill_rx`: RXD 24 B; group 4 (+16), 1 (+16), 2 (+8), 3 (+8, P-RXV: RCPI0/1 in its
dword 1), 5 (+72; RCPI in its dword 0 when present); + 2 × HDR_OFFSET; FCS-error frames and translated headers are skipped.
Beacons (fc 0x80) and probe responses (fc 0x50) count. Per BSS: channel from RXD3 [15:8], DS-parameter channel, best RSSI
= max over chains of (RCPI − 220) / 2 (negative only), SSID length (0 = hidden), frame count. Logged:
`K-wf   bss N: ch C (ds D) rssi R dBm ssid_len L frames F`. **SSID and BSSID are never logged**; the BSSID is kept only in
memory to tell BSSs apart (64 entries) and wiped after the log. `mt6897_wf_stats[12]` = number of BSS.

Ring sizes stay those of v108f (1 MiB window: RX0 128, RX2 64, RX3 64 buffers of 2 KiB). Beacons from ~10-30 APs over ~22
channels fit easily at 1 ms polling; a ring that runs full only drops frames (the scan itself is not affected).

## 5. Teardown (DOWN 0x080)

If no SCAN_DONE came: CE 0x1b cancel `{seq_num 1, is_ext 0, rsv[2]}` (mt76_connac_mcu.c:1858-1880); then CE 0x11 BSS
deactivate (same payload, active 0); then WFDMA DMA off and idle, ring dump, unsolicited counts by id. The firmware keeps
running until the 300 s reset; with the BSS down and no scan it has nothing to do on the air (radio idle). Radio power-off
(EXT 0x05 RADIO_ON_OFF) is not sent: the vendor has it, but it is not needed and every extra command is a risk.

## 6. Bit layout (hwf)

| Bit | Name | |
|---|---|---|
| 0x001-0x100, 0x8000 | as v108f | OWN, RING, TS, PHY, START, CAP, NVR, DOWN, EXP, DRY |
| 0x200 | MODE | DBDC off + RX filter |
| 0x400 | BSS | BSS 0 activate |
| 0x800 | DOM | channel domain (two messages) |
| 0x1000 | SCAN | one passive scan + 10 s of polling + tally |
| 0x2000 | MACEN | EXT 0x46 MAC enable before DOM (fallback if the scan does nothing) |
| 0x4000 | ACTIVE | active scan (probe requests on the air) — off by default |

Chain: OWN → RING → TS → PHY → START → CAP → NVR → MODE → BSS → DOM → SCAN. Runs (with `hcs=0x1fff cpus=1`):
`hwf=0x2ff` (fixed CAP + MODE), `0x6ff`, `0xeff`, `0x1eff` (scan); if the scan reports nothing and no SCAN_DONE:
`0x3eff` (with MAC enable).

## 7. Risks

1. **Regulatory**: the country is unknown to us; "00" with no DFS channels and a passive scan sends nothing on the air.
   ACTIVE (0x4000) transmits probe requests on 2.4/5 GHz channels allowed nearly everywhere (1-11 are, 12-13 and 5 GHz
   UNII-1/3 not everywhere for active use) — keep it off unless the user's country allows it.
2. **Firmware lock-up**: buntOS saw the firmware stop answering for a channel list longer than 7 channels in the *new* domain
   form (0062) — this uses the old form with 3 sets, as buntOS. A wrongly laid out scan request is ignored silently (0063) —
   this follows 0063 exactly; the outcome "no SCAN_DONE, no frames" is then logged, cancelled and torn down.
3. **Event ring overflow** (64 slots): drained in every wait and after every command; overflow only delays events.
4. **Privacy**: SSIDs/BSSIDs never leave memory; the device MAC is sent to the firmware (as Android does) but never logged.
5. **Bus/DMA**: no new registers or memory; only commands over the existing rings.
6. **Leaving the BSS active into the reset**: covered by DOWN; without DOWN the firmware keeps an idle station BSS until the
   reset (harmless, Android re-initialises Wi-Fi).

## 8. Open questions

1. Is BSS activate (CE 0x11) needed for a scan at all, and is DBDC off needed? (Vendor does both; kept.)
2. Does the firmware need EXT 0x46 MAC enable / EXT 0x4e RX path / tx power tables (CE 0x5d) before it scans? buntOS sends
   them through mac80211; the vendor does not send 0x46. MACEN (0x2000) is the first fallback; RX path and power are not in
   this draft.
3. Which ring the scan frames arrive on (0 or 2 with flag 1) — both are parsed; the log shows it (frame counts per ring could
   be added if needed).
4. The SCAN_DONE payload layout (seq, sparse channel count, state, version …) is logged raw; the gen4m struct name is
   `EVENT_SCAN_DONE`.
5. RCPI positions are the mt7921 PCIe ones (P-RXV); if the RSSI values look wrong (e.g. all −110), the SoC firmware may put
   RCPI elsewhere.
