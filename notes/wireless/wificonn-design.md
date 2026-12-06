# MT6897 Wi-Fi stage D: join the test AP, WPA2-PSK, one DHCP exchange (`hwf` v110, draft)

Status: draft for review (reviewer first). Not built, not run. Code: `Mt6897WifiConn.cpp` — successor of v109d
(`package/Mt6897WifiFw.cpp`, 2b683fd), same entry point; it **replaces** that file in the build. Everything of v109d is kept;
changes: credentials, country JP for DOM/SCAN, target capture in the scan, a general RX frame path, TX ring 0 frames, the
join steps, a longer teardown, secret wiping.

Sources: buntOS `0065` (legacy station commands: `mt7921_soc_mcu_set_bss` CE 0x12 116 B :1124-1209, `..._add_dev` CE 0x11,
`..._sta_update` CE 0x13 200 B :1276-1391, `..._add_key` CE 0x07 64 B :1406-1469, `..._set_roc/_abort_roc` CE 0x1c 24 B
:1482-1522, ROC grant event 0x10 :327-365, RX header translation off :114-123, structs :692-865), `0064` (where mt7921 calls
them: add_dev at add_interface, add_bss + sta_update(ASSOC) at the ASSOC event, set_roc for mgd_prepare_tx), `0062`
(domain), `0063` (scan); buntOS checklist :1116-1126 (what the device answered); mainline mt76 in tb375fc-linux:
`mt76_connac_mac.c` write_txwi :504-620 / _80211 :410-503 / write_hw_txp :162-197, `mt76_connac2_mac.h` TXD/RXD bits,
`mt76_connac.h` TXP :145-165, `mt7921/main.c` sta_add :808-855, sta_event :857-888, mgd_prepare_tx :1429-1442,
`mt792x_core.c` init_wcid :843-856 (wcid 0 global, so the AP is wcid 1), `mt7921/mac.c` fill_rx :248-256 (IV/MIC stripped);
WPA2: `third_party/hakios/xnu-kernel-mtk-helio/kernel/overlay/bsd/dev/hakios_wpa.c` + `sys/hakios_wpa.h` (MIT; its own
SHA-1, HMAC-SHA1, PBKDF2, PRF, AES decrypt + key unwrap, EAPOL message handling; tested against standard vectors there).

## 1. Credentials (private, linked like the NVRAM)

Input `/root/stage2/private/wifi-test.conf`: line 1 SSID, line 2 WPA2 passphrase, line 3 country ("JP").
Proposed generator `scripts/gen-wifi-cred.py <conf> <out.c>` (run by `build-tb375fc-legacy-display.py` next to the NVRAM
generator; output into the build directory, mode 0600, never into Git):
- reads the three lines (strip `\r\n`), checks SSID 1-32 bytes, passphrase 8-63 printable, country 2 letters;
- computes **PMK = `hashlib.pbkdf2_hmac('sha1', passphrase, ssid, 4096, 32)`** — the passphrase itself is not emitted;
- writes `const uint8_t hakios_wifi_ssid[32]`, `const uint32_t hakios_wifi_ssid_len`, `const uint8_t hakios_wifi_pmk[32]`,
  `const char hakios_wifi_country[2]` as hex arrays; with the file absent it writes zeros (`ssid_len 0` = no join);
- prints nothing but "wifi credentials: present/absent" (no values, no lengths).
The built kernel then contains the SSID and the PMK: like the NVRAM, the image must never be published.
Build also adds `hakios_wpa.c` from the path above as a C object with `-DKERNEL` and `-I .../kernel/overlay/bsd`. (The draft
declares `struct lx_wpa` itself for C++; including `sys/hakios_wpa.h` inside `extern "C"` is better once the include path is set.)
Also needed from XNU: `read_random()` (bsd/sys/random.h) for the SNonce and the DHCP xid.

## 2. Bit layout (hwf, 32-bit; decimal is fine for the boot-args length)

| Bit | Name | |
|---|---|---|
| 0x1 … 0x1000, 0x2000, 0x4000, 0x8000 | as v109 | OWN RING TS PHY START CAP NVR DOWN EXP MODE BSS DOM SCAN MACEN ACTIVE DRY |
| 0x10000 | JOIN | target check, MDP_DCR0 header translation off, CE 0x13 STA state 1, CE 0x1c JOIN + grant 0x10, Authentication |
| 0x20000 | ASSOC | Association Request/Response, CE 0x12 BSS connected, CE 0x13 state 3 (answered), CE 0x1c abort |
| 0x40000 | 4WAY | EAPOL 1-4 with `lx_wpa_message()` |
| 0x80000 | KEYS | CE 0x07 pairwise (wcid 1) + group (wcid 19 − index, RSC) |
| 0x100000 | DHCP | DHCPDISCOVER (protected), wait for OFFER |
| 0x200000 | HT | HT caps + WMM in the Association Request, QoS data — off by default |

Chain: … SCAN → JOIN → ASSOC → 4WAY → KEYS → DHCP. With any bit ≥ 0x10000 (and credentials present) DOM uses the
credentials' country (only "JP" is implemented: 2.4 GHz 1-13, 5 GHz 36-48, passive set empty) and SCAN skips 149-165; the
teardown then runs on every path even without DOWN.
Runs (`hcs=0x1fff cpus=1`): JOIN `hwf=0x11eff` (73471), ASSOC `0x31eff` (204543), 4WAY `0x71eff` (466687), KEYS `0xf1eff`
(990975), DHCP `0x1f1eff` (2039551). With an active scan add 0x4000 (e.g. `0x1f5eff` = 2055935).

## 3. Sequence (mac80211 + buntOS order, reduced to one station)

1. **SCAN** (v109) records the target when the SSID IE equals the private SSID (compared in memory): BSSID (memory only),
   channel (DS IE, else RXD3), best RSSI, capability, beacon interval, Supported/Extended rates, HT/WMM presence, RSN group
   cipher, pairwise ciphers, AKMs, RSN capabilities. Logged: `ch, rssi, capab, rates n+m, ht, wmm, rsn, group, pairwise, akm,
   rsn_caps` — numbers only (00-0f-ac types: 4 CCMP, 2 TKIP; AKM 2 PSK, 6 PSK-SHA256, 8 SAE).
2. **JOIN**: refuse unless RSN with group CCMP, pairwise CCMP, AKM PSK, and MFP not required (RSN caps bit 6).
   MDP_DCR0 (0x820cd000 → AP 0x1840f000) bit 19 RX_HDR_TRANS cleared (0065:114-123; mt7921_mac_init sets it on PCIe; here
   the state is unknown, translated frames are still parsed). CE 0x13 state 1 (sta_idx = wlan_idx 1, type 0x41, AP address,
   aid 0, listen 10, OFDM/ERP phy types, op/basic rate bits from the beacon, version 1, RTS legacy, fixed rate CCK1/OFDM6,
   A-MPDU 1/1, BA 64/64, pfmu 0xffff). CE 0x1c request {bss 0, token 1, CH_REQ, chan, band, 20/40, JOIN, dbdc AUTO,
   2000 ms}; wait event 0x10 ≤ 4 s: token 1, status 0 (logged: channel, interval). Authentication (open system, seq 1) out;
   answer seq 2 status 0 within 1 s, 3 tries.
3. **ASSOC**: Association Request: capability = AP's & (ESS | Privacy | short preamble | short slot), listen 10, SSID, the AP's
   Supported (+Extended) Rates, our RSN element `30 14 01 00 000fac04 0100 000fac04 0100 000fac02 0000` (22 B; exactly what
   message 2 carries), [HT caps + WMM with bit 0x200000]. Answer status 0 → AID. Then, as mt7921 at the ASSOC event (0064):
   CE 0x12 BSS connected (SSID, BSSID, rates, ap_sta 1, WPA2_PSK 7, CCMP 6, rlm channel/band, nss 2, bmc wcid 19, dbdc AUTO),
   CE 0x13 state 3 with need_resp (answer awaited ≤ 3 s, any non-unsolicited event id with our seq), CE 0x1c abort
   (mgd_complete_tx).
4. **4WAY**: `struct lx_wpa` gets the PMK, both addresses, a fresh SNonce (`read_random`) and our RSN element. EAPOL frames from
   the AP (data, LLC/SNAP 88 8e) go to `lx_wpa_message()`; its replies (message 2, message 4) go out as unprotected data frames
   (ToDS, VO). Log per message: length and "message 1/3 answered" or the function's `why` text (generic, no values).
5. **KEYS**: CE 0x07 pairwise {add, tx_key 1, pairwise 1, peer = BSSID, bss 0, CCMP 4, id 0, len 16, wlan 1, TK}; group
   {add, id = index, len 16, wlan 19 − index, GTK, RSC = message 3's RSC (buntOS leaves it 0)}. Both commands are wiped from
   the staging buffer and the DMA window after the DMA took them.
6. **DHCP**: DHCPDISCOVER (xid random, broadcast flag, options 53 = 1, 55 = 1, 3, 6) as a protected data frame
   (FC Protected + TXD3 PROTECT_FRAME, no IV in the frame — hardware CCMP, as mt76 for CCMP without GENERATE_IV), BE queue, to
   ff:ff:ff:ff:ff:ff. Wait ≤ 2.5 s, 2 tries, for UDP 67→68 with our xid (broadcast replies are decrypted with the GTK, unicast
   with the PTK; RXD1 SEC_MODE ≠ 0 and no CM/CLM = decrypted, IV/MIC stripped). Logged: "OFFER received, message type, size",
   plus counts of data frames (protected/other) and TX-free notices — no addresses.

## 4. TX ring 0 frames (CT mode, as mt7921e_tx_prepare_skb)

Slot (16 × 4 KiB at window +0xa0000): 32-byte TXD + 32-byte hw TXP, the frame at +0x100. Descriptor: buf0 = slot, SD_LEN0 64,
LAST_SEC0 (the frame is reached through the TXP). TXD (mt76_connac2_mac_write_txwi):
dw0 TX_BYTES = len + 32, PKT_FMT 0 (CT), Q_IDX (3 VO for management/EAPOL, 1 BE for DHCP);
dw1 LONG_FORMAT | WLAN_IDX 1 | OWN_MAC 0 | HDR_FORMAT 2 (802.11) | HDR_INFO hdrlen/2 | TID 0;
dw2 FRAME_TYPE | SUB_TYPE | MULTICAST | FIX_RATE | HTC_VLD; dw3 REM_TX_COUNT 15 | PROTECT_FRAME (DHCP) | BA_DISABLE;
dw6 FIXED_BW | TX_RATE (0x4b OFDM 6M on 5 GHz, 0x00 CCK 1M on 2.4 GHz); dw7 TYPE | SUB_TYPE.
TXP: msdu_id[0] = token | 0x8000; ptr[0] = {buf0 = frame, len0 = len | LEN_LAST}. Completion = dma_idx reaches cpu_idx
(100 ms); TX-free notices on RX ring 3 are counted. Every frame goes at the basic rate (simplest; mac80211 does this for
management and EAPOL anyway).

## 5. RX path

Rings 0 and 2 (frames: type 2, 8, or 7 with flag 1); RXD + groups + 2·HDR_OFFSET as v109. Beacons/probe responses → tally
and target; everything else → `join_frame()`: only frames addressed to us or broadcast **and** sent by the target BSSID count.
Management: Authentication (seq, status), (Re)Association Response (status, AID), Deauthentication/Disassociation (reason).
Data: QoS header length, LLC/SNAP check, then EAPOL → mailbox (≤ 640 B), IPv4/UDP 67→68 with our xid → DHCP flag. Frames with
a translated header (RXD2 bit 13) are parsed as DA, SA, EtherType.

## 6. Teardown (every path once a join was asked for)

Deauthentication (reason 3) if associated → CE 0x07 removal of both keys → CE 0x14 STA remove {0, wcid 1, bss 0} → CE 0x12
disconnected → CE 0x1c abort if still held → scan cancel if running → CE 0x11 BSS deactivate → WFDMA off → ring dump. Then
`wipe_secrets()`: the WPA state (PMK copy, KCK/KEK, TK, GTK, nonces), the target record (BSSID), our MAC copy, mailboxes, frame
and answer buffers, and the TX frame slots in the DMA window.

## 7. Risks

1. **Wrong command layout** (CE 0x12/0x13/0x07/0x1c are reconstructed from buntOS's structs; sizes checked by its
   BUILD_BUG_ONs: 116, 200, 64, 24). A mismatch shows as no grant / no answer / auth or EAPOL not going out — bounded waits,
   then teardown.
2. **TX path untested on this bus**: first host-built frames on ring 0 (CT TXD + TXP). If the DMA takes them but nothing is
   answered, check TX-free counts; fallback is the vendor's management path (none known) — open question 2.
3. **Hardware encryption details** (Protected bit + no IV in the frame): if DHCP gets no answer while EAPOL worked, the
   first variant to try is the Protected bit cleared (hardware sets it), then 8 bytes of IV space.
4. **Keys and identity**: SSID/PMK in the kernel image; keys in two command buffers and the DMA window (wiped); nothing of
   them in the log. The AP sees our real MAC (from the NVRAM), as with Android.
5. **Air**: authentication/association/EAPOL/DHCP and a deauthentication are sent on the AP's channel (JP W52 36-48 or 2.4 GHz),
   at the basic rate; the scan is passive unless ACTIVE. No DFS channel is used.
6. **A half-joined AP state** if the run dies between steps: the AP times the station out; the deauthentication on the
   normal path keeps it clean.
7. **Event ids**: the ROC grant is 0x10 (buntOS); the CE 0x13 state-3 answer id is not known (any non-unsolicited id with our
   seq is taken) — logged.

## 8. Open questions

1. Is the STA record state 1 (before authentication) and the JOIN channel privilege enough for the firmware to put our
   management frames on the air, or does it also need EXT 0x46 MAC enable (bit 0x2000) / tx power tables (not in this draft)?
2. Does the firmware accept management frames from the host on ring 0 in CT mode (buntOS: mac80211 does exactly this through
   mt76; so yes, expected), and does it need TXD5 PID / TX status to retry?
3. Does the 5 GHz AP accept a legacy (non-HT, non-WMM) station? If the association is refused (e.g. status 27 "HT required"),
   rerun with HT (0x200000); the HT caps in the draft are a conservative 20 MHz set.
4. CE 0x13 state-3 answer id, and whether CE 0x12 must precede it (0064 order is kept).
5. The GTK RSC in CE 0x07 (buntOS sends 0): if broadcast frames are dropped as replays, send 0.
6. MDP_DCR0 address via the fixed map (0x820cd000 → 0x40f000) is derived, not taken from a log.
