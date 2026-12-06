/*
 * HakiOS a80211 (draft, not built): Apple80211, answered in the kernel, for iPadOS 17.7.11 (21H461).
 *
 * Ported from oosexgang/xnu-kernel-mtk-helio fa0e15f kernel/overlay/bsd/dev/hakios_apple80211.c (MIT, per that tree's
 * NOTICE), whose layouts were read out of 16.5 (20F66). The 17.7.11 changes come from notes/wireless/apple80211-17-abi.md
 * (static reading of 21H461's IO80211.framework and wifid) and are marked "17:" below:
 *   - SCAN_REQ (10) is 5520 bytes: a 64-byte scan UUID string at +0x154c. Both 5456 and 5520 are accepted.
 *   - SCAN_RESULT (11) and CURRENT_NETWORK (103) are 1228 bytes: the caller's scan UUID at +0x48c is echoed back.
 *   - STATE (13) is read from an 8-byte buffer {version, state} at +4 (as well as req_val, as before).
 *   - ASSOCIATE (20) is 856 bytes; the first 0x88 bytes (up to the key) are as in 16.5 and are all that is read.
 *   - answered cheaply: PROTMODE (6), NOISE (17), COUNTRY_CODE (51, get "JP" / set accepted), and the sets UniXNU evb10
 *     saw 21H461's wifid make at every state change (383, 470, 471) and ABORT_SCAN (382): accepted, nothing done.
 *   - DRIVER_VERSION / HARDWARE_VERSION (43/44) name the MT6897 driver.
 * Other package changes: package headers, the lock allocated in hakios_apple80211_init(), hakios_input.h dropped.
 * UNVERIFIED on the device: everything marked "17:" (static analysis only), and the cached scan (scan type 3) below.
 *
 * The system's Wi-Fi side -- wifid, and through it Settings and the status bar -- talks to a Wi-Fi driver in requests
 * that are, where the driver offers no user client, ioctls: SIOCGA80211 and SIOCSA80211 on any socket, with a struct
 * apple80211req that names the interface, a request type, a value, and a buffer in the caller's memory. XNU hands an
 * interface ioctl it does not know to the interface (ifioctl -> ifnet_ioctl, unchanged xnu-10063), so they arrive in
 * HakiosNet.c, which passes them here.
 *
 * What is asked is answered from the station boundary (hakios_sta.h). What happens there by itself is told to the system
 * the way a driver tells it: kernel events of class 6 (IEEE 802.11), subclass 1, whose code is Apple80211's own event
 * number and whose data begins with the interface's name in 16 bytes.
 *
 * Every request is written to the log -- who asks, get or set, the type, the value, the length -- because which of them
 * wifid needs is found that way. Never what a request carries: a network's name or its key may be in there.
 *
 * A join: ASSOCIATE (20) carries the network's name, perhaps its access point, and either the passphrase as typed
 * (cipher 10) or the 32-byte PMK wifid derived (cipher 6: what UniXNU evb10 saw on 21H461), and is answered at once; when
 * the station has joined or failed, event 9 says so, and ASSOCIATE_RESULT (21) gives the outcome as one of Apple80211's
 * result numbers: 1 success, 21 "invalid PMK" (a wrong passphrase), 9 a timeout, 2 anything else.
 */
#include <kern/kalloc.h>
#include <kern/locks.h>
#include <libkern/libkern.h>
#include <sys/errno.h>
#include <sys/kern_event.h>
#include <sys/kernel.h>
#include <sys/proc.h>
#include <sys/sockio.h>
#include <sys/systm.h>
#include "hakios_net.h"
#include "hakios_sta.h"
#include "hakios_wlan.h"

#define SIOCSA80211             0x802869c8u     /* _IOW('i', 200, struct apple80211req) */
#define SIOCGA80211             0xc02869c9u     /* _IOWR('i', 201, struct apple80211req) */

struct apple80211req {
	char req_if_name[16];
	int32_t req_type;
	int32_t req_val;
	uint32_t req_len;
	user_addr_t req_data __attribute__((aligned(8)));
};
_Static_assert(sizeof(struct apple80211req) == 40 && offsetof(struct apple80211req, req_data) == 32, "17: 40-byte request");

/* (as far as they have come by: the names help reading the log; 17: names from 21H461's _convertApple80211IOCTLToString) */
static const char *
type_name(int32_t type)
{
	static const struct {
		int32_t type;
		const char *name;
	} names[] = {
		{ 1, "SSID" }, { 2, "AUTH_TYPE" }, { 3, "CIPHER_KEY" }, { 4, "CHANNEL" }, { 5, "POWERSAVE" }, { 6, "PROTMODE" },
		{ 7, "TXPOWER" }, { 8, "RATE" }, { 9, "BSSID" }, { 10, "SCAN_REQ" }, { 11, "SCAN_RESULT" }, { 12, "CARD_CAPABILITIES" },
		{ 13, "STATE" }, { 14, "PHY_MODE" }, { 15, "OP_MODE" }, { 16, "RSSI" }, { 17, "NOISE" }, { 18, "INT_MIT" }, { 19, "POWER" },
		{ 20, "ASSOCIATE" }, { 21, "ASSOCIATE_RESULT" }, { 22, "DISASSOCIATE" }, { 23, "STATUS_DEV_NAME" }, { 24, "IBSS_MODE" },
		{ 25, "HOST_AP_MODE" }, { 26, "AP_MODE" }, { 27, "SUPPORTED_CHANNELS" }, { 28, "LOCALE" }, { 29, "DEAUTH" },
		{ 30, "COUNTERMEASURES" }, { 32, "RATE_SET" }, { 42, "STATION_LIST" }, { 43, "DRIVER_VERSION" },
		{ 44, "HARDWARE_VERSION" }, { 46, "RSN_IE" }, { 47, "BACKGROUND_SCAN" }, { 48, "AP_IE_LIST" }, { 49, "STATS" },
		{ 50, "ASSOCIATION_STATUS" }, { 51, "COUNTRY_CODE" }, { 54, "RADIO_INFO" }, { 57, "MCS" }, { 66, "MCS_INDEX_SET" },
		{ 79, "STA_STATS" }, { 80, "ROAM_THRESH" }, { 85, "IE" }, { 86, "SCAN_REQ_MULTIPLE" }, { 87, "BTCOEX_MODE" },
		{ 90, "SCANCACHE_CLEAR" }, { 94, "VIRTUAL_IF_CREATE" }, { 95, "VIRTUAL_IF_DELETE" }, { 103, "CURRENT_NETWORK" },
		{ 106, "RSSI_BOUNDS" }, { 107, "ROAM" }, { 117, "AWDL_SYNC_ENABLED" }, { 207, "CHANNELS_INFO" },
		{ 254, "HW_SUPPORTED_CHANNELS" }, { 382, "ABORT_SCAN" }, { 383, "?383 (property list, evb10)" },
		{ 423, "COUNTRY_BAND_SUPPORT" }, { 470, "?470 (flag, evb10)" }, { 471, "?471 (flag, evb10)" },
		{ 479, "WIFI_NOISE_PER_ANT" }, { 480, "BLOCKED_BANDS" },
	};

	for (unsigned i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
		if (names[i].type == type) {
			return names[i].name;
		}
	}
	return "?";
}

/* ---- the layouts ------------------------------------------------------------------------------------------ */

#define CHANNEL_20MHZ           0x2u
#define CHANNEL_2GHZ            0x8u
#define CHANNEL_5GHZ            0x10u
#define CHANNEL_ACTIVE          0x80u           /* the radio may send there */
#define CHANNEL_DFS             0x100u

struct apple80211_channel {
	uint32_t version, channel, flags;
};

/* SUPPORTED_CHANNELS (27) and HW_SUPPORTED_CHANNELS (254): 4824 bytes (17: same) */
struct apple80211_channels {
	uint32_t version, count;
	struct apple80211_channel channels[401];
	uint32_t unused;
};

/* CHANNELS_INFO (207): 10016 bytes; of each channel a byte in each of several rows, and a word of flags (17: same) */
struct apple80211_channels_info {
	uint8_t unknown_0[12];
	uint16_t count;
	uint8_t unknown_1[800];
	uint8_t number[400], indoor[400], dfs[400], passive[400], wide_40[400], wide_80[400];
	uint8_t unknown_2[1602];
	uint32_t flags[400];
	uint8_t unknown_3[3600];
} __attribute__((packed));

/* SCAN_REQ (10): 17: 5520 bytes (16.5: 5456). +0x154c is new: the scan's UUID as uuid_unparse() text, in 64 bytes. */
#define SCAN_REQUEST_LEGACY     5456u
struct apple80211_scan_request {
	uint32_t version, bss_type;
	uint8_t bssid[6], unused_0[2];
	uint32_t ssid_length;
	uint8_t ssid[32];
	uint32_t scan_type;                     /* 1: asking, 2: listening only; 3: the results already held (UniXNU-sheng, 27) */
	uint32_t phy_mode;
	uint16_t dwell_ms, unused_1;
	uint32_t rest_ms;
	uint32_t channel_count;
	struct apple80211_channel channels[400];
	uint64_t flags;
	uint32_t rssi_threshold;                /* (default 0x80000000) */
	uint32_t name_count;                    /* networks asked for by name, each in 56 bytes */
	uint8_t names[10][56];
	uint32_t short_ssid;
	char uuid[64];                          /* 17 */
	uint32_t unused_3;
};

/* SCAN_RESULT (11) and CURRENT_NETWORK (103): 17: 1228 bytes (16.5: 1164); the caller's scan UUID at +0x48c */
struct apple80211_scan_result {
	uint32_t version;
	struct apple80211_channel channel;
	uint16_t noise_known;
	int16_t noise, snr, rssi;
	uint16_t beacon_interval, capability;
	uint8_t bssid[6];
	uint8_t rate_count, unused_0;
	uint32_t rates[15];                     /* Mbit/s */
	uint8_t ssid_length, ssid[32], unused_1[3];
	uint32_t age_ms;
	uint8_t flags, unused_2;
	uint16_t elements_length;               /* comes in as the room there is */
	uint8_t elements[1024];
	char uuid[64];                          /* 17: the caller's, echoed */
};

/* ASSOCIATE (20): 17: 856 bytes (16.5: 592). Up to the key as 16.5; RSN element length @204 and the element @206 (built
 * by the framework, unused here, we send our own); fields after +463 unknown and unused. */
#define ASSOCIATE_17            856u
struct apple80211_assoc {
	uint32_t version;
	uint16_t mode, auth_lower, auth_upper, unused_0;
	uint32_t ssid_length;
	uint8_t ssid[32];
	uint8_t bssid[6], unused_1[2];
	uint32_t key_version, key_length, key_cipher;   /* cipher 10: a passphrase as typed; 6: the PMK (32 bytes) */
	uint16_t key_flags, key_index;
	uint8_t key[64];
	uint8_t rest[ASSOCIATE_17 - 0x88];
};

#define CIPHER_PMK              6
#define CIPHER_PASSPHRASE       10

/* the link event's data (at least 32 bytes, or the framework drops the event; 17: same, _dispatchLinkChangedEvent) */
struct apple80211_link_changed {
	uint8_t down, unused_0[3];
	int32_t rssi;
	uint16_t snr, noise;
	uint8_t unused_1[4];
	uint8_t involuntary, unused_2[3];
	uint32_t reason, subreason;
	uint8_t unused_3[4];
};

_Static_assert(sizeof(struct apple80211_assoc) == ASSOCIATE_17 && offsetof(struct apple80211_assoc, key) == 0x48 &&
    offsetof(struct apple80211_assoc, rest) == 0x88, "17: the association request as 21H461 __performAssociation fills it");
_Static_assert(sizeof(struct apple80211_link_changed) == 32 && offsetof(struct apple80211_link_changed, reason) == 0x14,
    "the link event as 21H461 reads it");
_Static_assert(sizeof(struct apple80211_channels) == 4824, "the channel list as 21H461 has it");
_Static_assert(sizeof(struct apple80211_channels_info) == 10016 && offsetof(struct apple80211_channels_info, number) == 0x32e &&
    offsetof(struct apple80211_channels_info, flags) == 0x12d0, "the channels' description as 21H461 has it");
_Static_assert(sizeof(struct apple80211_scan_request) == 5520 && offsetof(struct apple80211_scan_request, scan_type) == 0x34 &&
    offsetof(struct apple80211_scan_request, channels) == 0x48 && offsetof(struct apple80211_scan_request, flags) == 0x1308 &&
    offsetof(struct apple80211_scan_request, rssi_threshold) == 0x1310 && offsetof(struct apple80211_scan_request, names) == 0x1318 &&
    offsetof(struct apple80211_scan_request, short_ssid) == 0x1548 && offsetof(struct apple80211_scan_request, uuid) == 0x154c,
    "17: the scan request as 21H461 __getScanData fills it");
_Static_assert(sizeof(struct apple80211_scan_result) == 1228 && offsetof(struct apple80211_scan_result, ssid_length) == 0x60 &&
    offsetof(struct apple80211_scan_result, age_ms) == 0x84 && offsetof(struct apple80211_scan_result, elements_length) == 0x8a &&
    offsetof(struct apple80211_scan_result, elements) == 0x8c && offsetof(struct apple80211_scan_result, uuid) == 0x48c,
    "17: a scan's result as 21H461 __dispatchAsyncScanEvent / __addScanResultToList read it");

/* Apple80211's events (APPLE80211_M_...; 17: same numbers) */
enum { EVENT_POWER_CHANGED = 1, EVENT_SSID_CHANGED = 2, EVENT_BSSID_CHANGED = 3, EVENT_LINK_CHANGED = 4, EVENT_ASSOC_DONE = 9,
       EVENT_SCAN_DONE = 10 };

static const char interface_name[16] = "en0";   /* (HakiosNet.c makes one interface, and that is its name) */

static lck_grp_t *apple80211_lock_group;
static lck_mtx_t *apple80211_lock;
/*
 * v112 (reviewer): which of what the last scan heard a SCAN_RESULT request gets next -- one cursor per client instead of one
 * for all: keyed by the caller's scan UUID (17: the 64-byte text at +0x48c of the 1228-byte result buffer) when it carries
 * one, else by the calling process. All cursors start again when a scan is asked for or ends (apple80211_lock held).
 */
#define CURSORS_MOST            8
static struct {
	bool used;
	uint32_t key;                           /* FNV-1a of the UUID text; 0: none (then the process decides) */
	int pid;
	unsigned next;
	uint64_t stamp;                         /* last use, for replacing the oldest */
} cursors[CURSORS_MOST];
static uint64_t cursor_clock;

static void
cursors_reset(void)
{
	bzero(cursors, sizeof(cursors));
}

static unsigned
cursor_take(uint32_t key, int pid)
{
	unsigned at = CURSORS_MOST, oldest = 0;

	for (unsigned i = 0; i < CURSORS_MOST; i++) {
		if (cursors[i].used && cursors[i].key == key && (key != 0 || cursors[i].pid == pid)) {
			at = i;
			break;
		}
		/* the slot to take if the caller has none: an unused one first, else the least recently used */
		if (cursors[oldest].used && (!cursors[i].used || cursors[i].stamp < cursors[oldest].stamp)) {
			oldest = i;
		}
	}
	if (at == CURSORS_MOST) {
		at = oldest;
		cursors[at].used = true;
		cursors[at].key = key;
		cursors[at].pid = pid;
		cursors[at].next = 0;
	}
	cursors[at].stamp = ++cursor_clock;
	return cursors[at].next++;
}

static uint32_t
uuid_key(const char *uuid, size_t size)
{
	uint32_t h = 2166136261u;
	size_t n = 0;

	for (; n < size && uuid[n] != 0; n++) {
		h = (h ^ (uint8_t)uuid[n]) * 16777619u;
	}
	return n == 0 ? 0 : (h != 0 ? h : 1);
}
static uint32_t join_result;                    /* of the last join asked for: 0 while it runs, then Apple80211's number */

void
hakios_apple80211_init(void)
{
	if (apple80211_lock != NULL) {
		return;
	}
	apple80211_lock_group = lck_grp_alloc_init("hakios-apple80211", LCK_GRP_ATTR_NULL);
	apple80211_lock = lck_mtx_alloc_init(apple80211_lock_group, LCK_ATTR_NULL);
}

/* ---- channels ---------------------------------------------------------------------------------------- */

static unsigned
channel_number(unsigned frequency)
{
	return frequency == 2484 ? 14 : frequency < 4000 ? (frequency - 2407) / 5 : (frequency - 5000) / 5;
}

static unsigned
channel_frequency(const struct apple80211_channel *channel)
{
	bool low = channel->flags & CHANNEL_2GHZ ? true : channel->flags & CHANNEL_5GHZ ? false : channel->channel <= 14;

	if (channel->channel == 0 || channel->channel > 196 || (channel->flags & 0x2000)) {     /* (0x2000: 6 GHz) */
		return 0;
	}
	return low ? (channel->channel == 14 ? 2484 : 2407 + 5 * channel->channel) : 5000 + 5 * channel->channel;
}

static void
channel_fill(struct apple80211_channel *channel, unsigned frequency, unsigned flags)
{
	channel->version = 1;
	channel->channel = channel_number(frequency);
	channel->flags = CHANNEL_20MHZ | (frequency < 4000 ? CHANNEL_2GHZ : CHANNEL_5GHZ) | (flags & HAKIOS_STA_CHANNEL_PASSIVE ?
	    0 : CHANNEL_ACTIVE) | (flags & HAKIOS_STA_CHANNEL_RADAR ? CHANNEL_DFS : 0);
}

/* ---- what the caller is given back ------------------------------------------------------------------- */

/* At most as many bytes as it has room for. */
static int
give(const struct apple80211req *request, const void *data, size_t length)
{
	return request->req_data == USER_ADDR_NULL ? 0 : copyout(data, request->req_data, length < request->req_len ? length :
	       request->req_len);
}

/*
 * v112d: a value-type answer as UniXNU-sheng 9a69dc2 WifiNet.cpp answer_value gives it: in req_val when the caller hands no
 * buffer (req_len 0), else as {version 1, value} in the buffer (and in req_val too).
 */
static int
give_value(struct apple80211req *request, uint32_t value)
{
	const uint32_t answer[2] = { 1, value };

	request->req_val = (int32_t)value;
	return request->req_len == 0 || request->req_data == USER_ADDR_NULL ? 0 : give(request, answer, sizeof(answer));
}

/*
 * v112d: "not joined" is ENOENT, as UniXNU-sheng answers SSID/BSSID/CHANNEL/RSSI/CURRENT_NETWORK when not associated (its
 * Settings joins work). v112c answered ENXIO ("device not configured") 54 times to wifid's CURRENT_NETWORK; whether 21H461
 * wifid reads ENXIO as an unusable interface is UNVERIFIED -- this removes the doubt.
 */
#define NOT_JOINED              ENOENT

/*
 * A network's name and information elements as long as the record says, but never past it: the record comes from the
 * radio's driver, and what is taken from it goes out to the system.
 */
static unsigned
bss_ssid_length(const struct hakios_sta_bss *bss)
{
	return bss->ssid_length <= sizeof(bss->ssid) ? bss->ssid_length : sizeof(bss->ssid);
}

static unsigned
bss_elements_length(const struct hakios_sta_bss *bss)
{
	return bss->elements_length <= sizeof(bss->elements) ? bss->elements_length : sizeof(bss->elements);
}

/* An access point in the form a scan's result has; the caller has said how much room for elements there is. */
static int
give_network(const struct apple80211req *request, const struct hakios_sta_bss *bss)
{
	struct apple80211_scan_result *result = kalloc_data(sizeof(*result), Z_WAITOK | Z_ZERO);
	unsigned room = sizeof(result->elements), elements = bss_elements_length(bss);
	char uuid[sizeof(result->uuid)] = { 0 };
	int error;

	if (result == NULL) {
		return ENOMEM;
	}
	/* the caller's room for elements, and (17) the caller's scan UUID, which goes back as it came */
	if (request->req_data != USER_ADDR_NULL && request->req_len >= offsetof(struct apple80211_scan_result, elements) &&
	    copyin(request->req_data, result, offsetof(struct apple80211_scan_result, elements)) == 0 && result->elements_length < room) {
		room = result->elements_length;
	}
	if (request->req_data != USER_ADDR_NULL && request->req_len >= sizeof(*result)) {
		(void)copyin(request->req_data + offsetof(struct apple80211_scan_result, uuid), uuid, sizeof(uuid));
	}
	bzero(result, sizeof(*result));
	result->version = 1;
	channel_fill(&result->channel, bss->frequency, 0);
	result->rssi = bss->rssi;
	result->noise = -95;                    /* (no noise measurement: a fixed floor, noise_known 0) */
	result->snr = (int16_t)(bss->rssi + 95);
	result->beacon_interval = bss->beacon_interval;
	result->capability = bss->capability;
	memcpy(result->bssid, bss->bssid, sizeof(result->bssid));
	result->ssid_length = (uint8_t)bss_ssid_length(bss);
	memcpy(result->ssid, bss->ssid, result->ssid_length);
	result->age_ms = bss->age_ms;
	result->elements_length = (uint16_t)(elements <= room ? elements : 0);
	memcpy(result->elements, bss->elements, result->elements_length);
	memcpy(result->uuid, uuid, sizeof(uuid));
	/* the rates it says it has (elements 1 and 50: units of 500 kbit/s, the top bit marks the ones everybody must have) */
	for (unsigned at = 0; at + 2 <= elements && at + 2 + bss->elements[at + 1] <= elements;
	    at += 2 + bss->elements[at + 1]) {
		for (unsigned i = 0; (bss->elements[at] == 1 || bss->elements[at] == 50) && i < bss->elements[at + 1]; i++) {
			unsigned rate = (bss->elements[at + 2 + i] & 0x7f) / 2;

			if (rate != 0 && rate <= 54 && result->rate_count < 15) {
				result->rates[result->rate_count++] = rate;
			}
		}
	}
	error = give(request, result, sizeof(*result));
	kfree_data(result, sizeof(*result));
	return error;
}

/* ---- get ---------------------------------------------------------------------------------------------- */

static int
get(struct apple80211req *request)
{
	struct hakios_sta_state *state;
	int error = 0;

	switch (request->req_type) {
	case 43:
	case 44: {                              /* the driver's and the hardware's name: the text alone, in 256 bytes */
		static const char name[256] = "hakios: MT6897 CONNSYS Wi-Fi (soc7_0, legacy station commands)";

		return give(request, name, sizeof(name));
	}
	case 12: {
		/*
		 * What the card can do, a bit each (APPLE80211_CAP_*): the bits alone, from the first (the framework hands in a
		 * buffer that begins after the old header's version word; 17: len 16, read from +4 -- the same bytes). AES,
		 * AES-CCM, power management, short slot and preamble, WPA2, WME, short guard interval at 20 MHz. Read wrong, the
		 * framework sees no WPA2 and builds no join for a WPA2 network ("Unable to join").
		 */
		uint8_t bits[13] = { 0 };
		/* v112d: + 22 (named scan) and 46 (scan-done event), as UniXNU-sheng WifiScan.h sheng_wifi_caps_fill (27; UNVERIFIED
		 * on 17: the framework may wait for SCAN_DONE only, or scan only, when 46 is set) */
		static const uint8_t has[] = { 2, 3, 6, 9, 10, 14, 17, 19, 22, 46 };

		for (unsigned i = 0; i < sizeof(has); i++) {
			bits[has[i] / 8] |= (uint8_t)(1u << (has[i] % 8));
		}
		return give(request, bits, sizeof(bits));
	}
	case 19: {                              /* the radio's power: one radio. Until the driver is up it counts as on: it */
		struct {                        /* is being brought up, and the system asks this once, early */
			uint32_t version, radios, state[4];
		} answer = { .version = 1, .radios = 1, .state = { !hakios_sta_present() || hakios_sta_powered() } };

		return give(request, &answer, sizeof(answer));
	}
	case 5:                                 /* v112d: POWERSAVE: off (sheng: value 0) */
	case 18:                                /* v112d: INT_MIT: off */
	case 57:                                /* v112d: MCS: legacy rates only, index 0 */
		return give_value(request, 0);
	case 7:                                 /* v112d: TXPOWER (sheng: value 15) */
		return give_value(request, 15);
	case 423:                               /* v112d: COUNTRY_BAND_SUPPORT, asked with no buffer: 2.4 and 5 GHz (bits 0, 1; UNVERIFIED) */
		return give_value(request, 0x3);
	case 14: {                              /* v112d: PHY_MODE 12 bytes {version, supported, active} (sheng's form):
		                                 * supported AUTO|11A|11B|11G, active 11A on 5 GHz / 11G on 2.4 GHz when joined */
		struct hakios_sta_state *st = kalloc_data(sizeof(*st), Z_WAITOK | Z_ZERO);
		uint32_t answer[3] = { 1, 0x1 | 0x2 | 0x4 | 0x8, 0 };

		if (st == NULL) {
			return ENOMEM;
		}
		hakios_sta_state(st);
		if (st->phase == HAKIOS_STA_JOINED) {
			answer[2] = st->bss.frequency > 4000 ? 0x2 : 0x8;
		}
		kfree_data(st, sizeof(*st));
		return give(request, answer, sizeof(answer));
	}
	case 8: {                               /* v112d: RATE, Mbit/s as a value: the fixed OFDM 6M when joined */
		struct hakios_sta_state *st = kalloc_data(sizeof(*st), Z_WAITOK | Z_ZERO);
		uint32_t rate = 0;

		if (st == NULL) {
			return ENOMEM;
		}
		hakios_sta_state(st);
		rate = st->phase == HAKIOS_STA_JOINED ? 6 : 0;
		kfree_data(st, sizeof(*st));
		return give_value(request, rate);
	}
	case 15:                                /* the mode: a station (APPLE80211_M_STA) */
		request->req_val = 1;
		return 0;
	case 6: {                               /* 17: PROTMODE, 12 bytes {version, protmode (0 off), threshold} */
		struct {
			uint32_t version, protmode, threshold;
		} answer = { .version = 1 };

		return give(request, &answer, sizeof(answer));
	}
	case 51: {                              /* 17: COUNTRY_CODE, get len 3: the only domain the driver has */
		static const char code[3] = { 'J', 'P', 0 };

		return give(request, code, sizeof(code));
	}
	case 27:
	case 254: {                             /* the channels the radio may tune to */
		struct apple80211_channels *answer;
		struct hakios_sta_channel channels[96];
		unsigned count = hakios_sta_channels(channels, 96);

		if (count == 0 || (answer = kalloc_data(sizeof(*answer), Z_WAITOK | Z_ZERO)) == NULL) {
			return count == 0 ? ENXIO : ENOMEM;
		}
		answer->version = 1;
		answer->count = count;
		for (unsigned i = 0; i < count; i++) {
			channel_fill(&answer->channels[i], channels[i].frequency, channels[i].flags);
		}
		error = give(request, answer, sizeof(*answer));
		kfree_data(answer, sizeof(*answer));
		return error;
	}
	case 207: {                             /* ... and more of each */
		struct apple80211_channels_info *answer;
		struct hakios_sta_channel channels[96];
		unsigned count = hakios_sta_channels(channels, 96);

		if (count == 0 || (answer = kalloc_data(sizeof(*answer), Z_WAITOK | Z_ZERO)) == NULL) {
			return count == 0 ? ENXIO : ENOMEM;
		}
		answer->count = (uint16_t)count;
		for (unsigned i = 0; i < count; i++) {
			struct apple80211_channel channel;

			channel_fill(&channel, channels[i].frequency, channels[i].flags);
			answer->number[i] = (uint8_t)channel.channel;
			answer->dfs[i] = (channels[i].flags & HAKIOS_STA_CHANNEL_RADAR) != 0;
			answer->passive[i] = (channels[i].flags & HAKIOS_STA_CHANNEL_PASSIVE) != 0;
			answer->flags[i] = channel.flags;
		}
		error = give(request, answer, sizeof(*answer));
		kfree_data(answer, sizeof(*answer));
		return error;
	}
	case 21:                                /* how the last join went (0: not over yet; 17 also reads 0xffff as "not yet") */
		lck_mtx_lock(apple80211_lock);
		request->req_val = (int32_t)join_result;
		lck_mtx_unlock(apple80211_lock);
		return 0;
	case 11: {                              /* what the last scan heard, one access point a request; EIO: that was all */
		struct hakios_sta_bss *bss = kalloc_data(sizeof(*bss), Z_WAITOK);
		char uuid[64] = { 0 };
		unsigned index;
		bool there;

		if (bss == NULL) {
			return ENOMEM;
		}
		if (request->req_data != USER_ADDR_NULL && request->req_len >= sizeof(struct apple80211_scan_result)) {
			(void)copyin(request->req_data + offsetof(struct apple80211_scan_result, uuid), uuid, sizeof(uuid));
		}
		lck_mtx_lock(apple80211_lock);
		index = cursor_take(uuid_key(uuid, sizeof(uuid)), proc_selfpid());
		lck_mtx_unlock(apple80211_lock);
		there = hakios_sta_heard(index, bss);
		error = there ? give_network(request, bss) : EIO;
		kfree_data(bss, sizeof(*bss));
		return error;
	}
	default:
		break;
	}

	/* the rest is about the network joined, and there is none unless the station says so */
	if ((state = kalloc_data(sizeof(*state), Z_WAITOK)) == NULL) {
		return ENOMEM;
	}
	hakios_sta_state(state);
	switch (request->req_type) {
	case 13: {                              /* the state: APPLE80211_S_INIT 0, _SCAN 1, _AUTH 2, _ASSOC 3, _RUN 4 */
		/* 17: read from {version, state} at +4 of an 8-byte buffer (21H461 0x1dfd90f84); req_val kept for older readers */
		const uint32_t phase = state->phase == HAKIOS_STA_JOINED ? 4 : state->phase == HAKIOS_STA_JOINING ? 2 :
		    state->phase == HAKIOS_STA_SCANNING ? 1 : 0;
		const uint32_t answer[2] = { 1, phase };

		request->req_val = (int32_t)phase;
		error = give(request, answer, sizeof(answer));
		break;
	}
	case 1:                                 /* its name; the length goes back in the request */
		if (state->phase != HAKIOS_STA_JOINED) {
			error = NOT_JOINED;
		} else if ((error = give(request, state->bss.ssid, bss_ssid_length(&state->bss))) == 0) {
			request->req_len = bss_ssid_length(&state->bss);
		}
		break;
	case 9:                                 /* its access point's address */
		error = state->phase != HAKIOS_STA_JOINED ? NOT_JOINED : give(request, state->bss.bssid, 6);
		break;
	case 4: {                               /* its channel */
		struct {
			uint32_t version;
			struct apple80211_channel channel;
		} answer = { .version = 1 };

		if (state->phase != HAKIOS_STA_JOINED) {
			error = NOT_JOINED;
		} else {
			channel_fill(&answer.channel, state->bss.frequency, 0);
			error = give(request, &answer, sizeof(answer));
		}
		break;
	}
	case 16:                                /* how strongly it is heard: dBm, per radio and all together, twice over */
	case 17: {                              /* 17: NOISE has the same 52-byte form; a fixed floor (not measured) */
		const int32_t value = request->req_type == 16 ? state->bss.rssi : -95;
		struct {
			uint32_t version, radios, unit;
			int32_t each[4], all, each_ext[4], all_ext;
		} answer = { .version = 1, .radios = 1, .each = { value }, .all = value, .each_ext = { value }, .all_ext = value };

		/* (NOISE is answered whatever the state, as sheng does; RSSI only when joined) */
		error = state->phase != HAKIOS_STA_JOINED && request->req_type == 16 ? NOT_JOINED : give(request, &answer, sizeof(answer));
		break;
	}
	case 103:                               /* all of it, as a scan's result (17: 1228 bytes, from the link state) */
		error = state->phase != HAKIOS_STA_JOINED ? NOT_JOINED : give_network(request, &state->bss);
		break;
	case 2: {                               /* how it was joined: open system, then WPA2 with a passphrase */
		struct {
			uint32_t version, lower, upper, extended;
		} answer = { .version = 1, .lower = 1, .upper = state->phase == HAKIOS_STA_JOINED ? 8 : 0 };

		error = give(request, &answer, sizeof(answer));   /* v112d: answered in every state (sheng) */
		break;
	}
	default:
		error = EOPNOTSUPP;
		break;
	}
	kfree_data(state, sizeof(*state));
	return error;
}

/* ---- set ---------------------------------------------------------------------------------------------- */

static int
set_scan(const struct apple80211req *request, char *said, size_t said_size)
{
	struct apple80211_scan_request *asked;
	struct hakios_sta_scan *what;
	unsigned unknown = 0, uuid_length = 0;
	int error;

	/* 17: 5520 bytes; 16.5's 5456 still taken (the UUID then stays empty) */
	if (request->req_len != sizeof(*asked) && request->req_len != SCAN_REQUEST_LEGACY) {
		return EINVAL;
	}
	if (!hakios_sta_present()) {
		return EBUSY;                   /* (the radio is still being brought up: the framework tries again) */
	}
	asked = kalloc_data(sizeof(*asked), Z_WAITOK | Z_ZERO);
	what = kalloc_data(sizeof(*what), Z_WAITOK | Z_ZERO);
	if (asked == NULL || what == NULL || (error = copyin(request->req_data, asked, request->req_len)) != 0) {
		error = asked == NULL || what == NULL ? ENOMEM : error;
		goto out;
	}
	while (uuid_length < sizeof(asked->uuid) && asked->uuid[uuid_length] != 0) {
		uuid_length++;
	}
	if (asked->ssid_length <= sizeof(what->ssid)) {
		what->ssid_length = (uint8_t)asked->ssid_length;
		memcpy(what->ssid, asked->ssid, asked->ssid_length);
	}
	what->passive = asked->scan_type == 2;
	what->dwell_ms = asked->dwell_ms;
	/* (more channels than there is room to name: every channel) */
	for (unsigned i = 0; i < asked->channel_count && i < 400 && asked->channel_count <= 64; i++) {
		unsigned frequency = channel_frequency(&asked->channels[i]);

		if (frequency != 0) {
			what->frequencies[what->frequency_count++] = (uint16_t)frequency;
		} else {
			unknown++;
		}
	}
	snprintf(said, said_size, " (a scan: type %u, %u channels of which %u are not the radio's, %u ms on each, a name of %u bytes, "
	    "%u more names, flags %#llx, uuid %u chars)", asked->scan_type, asked->channel_count, unknown, asked->dwell_ms,
	    asked->ssid_length, asked->name_count, asked->flags, uuid_length);
	if (asked->scan_type == 3) {
		/* the results already held, read at once without a scan-done event (UniXNU-sheng 9a69dc2 on 27; UNVERIFIED on 17) */
		lck_mtx_lock(apple80211_lock);
		cursors_reset();
		lck_mtx_unlock(apple80211_lock);
		error = 0;
	} else if (asked->channel_count != 0 && asked->channel_count <= 64 && what->frequency_count == 0) {
		error = EINVAL;                 /* (nothing of what is asked for is a channel of this radio's) */
	} else {
		lck_mtx_lock(apple80211_lock);
		cursors_reset();
		lck_mtx_unlock(apple80211_lock);
		error = hakios_sta_ask_scan(what);
	}
out:
	if (asked != NULL) {
		kfree_data(asked, sizeof(*asked));
	}
	if (what != NULL) {
		kfree_data(what, sizeof(*what));
	}
	return error;
}

static int
set_join(const struct apple80211req *request, char *said, size_t said_size)
{
	struct apple80211_assoc *asked;
	struct hakios_sta_join *what;
	int error;

	/* 17: 856 bytes come; only the first 0x88 (up to the key) are read */
	if (request->req_len < offsetof(struct apple80211_assoc, rest)) {
		return EINVAL;
	}
	asked = kalloc_data(sizeof(*asked), Z_WAITOK | Z_ZERO);
	what = kalloc_data(sizeof(*what), Z_WAITOK | Z_ZERO);
	if (asked == NULL || what == NULL || (error = copyin(request->req_data, asked, offsetof(struct apple80211_assoc, rest))) != 0) {
		error = asked == NULL || what == NULL ? ENOMEM : error;
		goto out;
	}
	/* (lengths and kinds only: the name, the access point and the key stay out of the log) */
	snprintf(said, said_size, " (a join: %u bytes in all, a name of %u bytes, %s access point, authentication %#x/%#x, a key of %u "
	    "bytes of kind %u)", request->req_len, asked->ssid_length, asked->bssid[0] | asked->bssid[1] | asked->bssid[2] |
	    asked->bssid[3] | asked->bssid[4] | asked->bssid[5] ? "a given" : "any", asked->auth_lower, asked->auth_upper,
	    asked->key_length, asked->key_cipher);
	if (asked->ssid_length == 0 || asked->ssid_length > sizeof(what->ssid)) {
		error = EINVAL;
		goto out;
	}
	what->ssid_length = (uint8_t)asked->ssid_length;
	memcpy(what->ssid, asked->ssid, asked->ssid_length);
	memcpy(what->bssid, asked->bssid, sizeof(what->bssid));
	if (asked->key_length == 0) {
		what->security = HAKIOS_STA_OPEN;
	} else if (asked->key_cipher == CIPHER_PASSPHRASE && asked->key_length >= 8 && asked->key_length <= 63) {
		what->security = HAKIOS_STA_WPA2_PSK;
		what->passphrase_length = (uint8_t)asked->key_length;
		memcpy(what->passphrase, asked->key, asked->key_length);
	} else if (asked->key_cipher == CIPHER_PMK && asked->key_length == sizeof(what->pmk)) {
		what->security = HAKIOS_STA_WPA2_PSK;
		memcpy(what->pmk, asked->key, sizeof(what->pmk));
	} else {
		error = EINVAL;
		goto out;
	}
	lck_mtx_lock(apple80211_lock);
	join_result = 0;
	lck_mtx_unlock(apple80211_lock);
	error = hakios_sta_ask_join(what);
out:
	if (asked != NULL) {
		memset_s(asked, sizeof(*asked), 0, sizeof(*asked));
		kfree_data(asked, sizeof(*asked));
	}
	if (what != NULL) {
		memset_s(what, sizeof(*what), 0, sizeof(*what));
		kfree_data(what, sizeof(*what));
	}
	return error;
}

static int
set(const struct apple80211req *request, char *said, size_t said_size)
{
	switch (request->req_type) {
	case 20:
		return set_join(request, said, said_size);
	case 22:                                /* leave the network */
		return hakios_sta_ask_leave();
	case 19: {                              /* the radio's power */
		struct {
			uint32_t version, radios, state[4];
		} asked;
		int error;

		if (request->req_len < sizeof(asked) || (error = copyin(request->req_data, &asked, sizeof(asked))) != 0) {
			return request->req_len < sizeof(asked) ? EINVAL : error;
		}
		snprintf(said, said_size, " (power: %s)", asked.state[0] ? "on" : "off");
		return hakios_sta_ask_power(asked.state[0] != 0);
	}
	case 10:
		return set_scan(request, said, said_size);
	case 51:                                /* 17: COUNTRY_CODE set (8 bytes): noted, the domain stays JP */
	case 382:                               /* 17: ABORT_SCAN: the scan ends by itself within ~10 s */
	case 25:                                /* v112d: HOST_AP_MODE set by 21H461 wifid at start (v112c): no AP mode here; noted */
	case 419:                               /* v112d: set by wifid at start (v112c), meaning unknown: noted */
	case 473:                               /* v112d: set by wifid at start (v112c), meaning unknown: noted */
	case 5:                                 /* v112d: POWERSAVE set (sheng accepts it): the radio stays awake */
	case 383:                               /* 17: a property list at every state change (UniXNU evb10, 21H461) */
	case 470:                               /* 17: two flags at every state change (UniXNU evb10, 21H461) */
	case 471:
		return 0;
	default:
		return EOPNOTSUPP;
	}
}

/* ---- events -------------------------------------------------------------------------------------------- */

static void
post(uint32_t code, const void *data, uint32_t length)
{
	struct kev_msg message = { .vendor_code = KEV_VENDOR_APPLE, .kev_class = KEV_IEEE80211_CLASS, .kev_subclass = 1,
		                   .event_code = code };
	char name[16];

	memcpy(name, interface_name, sizeof(name));
	message.dv[0].data_length = sizeof(name);
	message.dv[0].data_ptr = name;
	if (length != 0) {
		message.dv[1].data_length = length;
		message.dv[1].data_ptr = __DECONST(void *, data);
	}
	kev_post_msg(&message);
}

/* What the station side says has happened (HakiosSta.c calls this, on its thread or the driver's). */
void
hakios_apple80211_event(enum hakios_sta_event event, int status)
{
	static unsigned said;

	if (said < 200) {
		said++;
		printf("apple80211: the station says: %s, %d\n", event == HAKIOS_STA_POWER ? "power" : event == HAKIOS_STA_SCAN_DONE ?
		    "a scan is over" : event == HAKIOS_STA_JOIN_DONE ? "a join is over" : "the link", status);
	}
	switch (event) {
	case HAKIOS_STA_POWER:
		post(EVENT_POWER_CHANGED, NULL, 0);
		break;
	case HAKIOS_STA_SCAN_DONE:
		lck_mtx_lock(apple80211_lock);
		cursors_reset();
		lck_mtx_unlock(apple80211_lock);
		post(EVENT_SCAN_DONE, NULL, 0);
		break;
	case HAKIOS_STA_JOIN_DONE:
		lck_mtx_lock(apple80211_lock);
		join_result = status == 0 ? 1 : status == EAUTH ? 21 : status == ETIMEDOUT ? 9 : 2;
		lck_mtx_unlock(apple80211_lock);
		post(EVENT_ASSOC_DONE, NULL, 0);
		break;
	case HAKIOS_STA_LINK: {
		struct apple80211_link_changed link = { .down = status != 1, .involuntary = status != 1 && status != 0,
			                                .reason = status != 1 && status != 0 ? 4 : 0 };      /* (4: gone, not asked) */
		struct hakios_sta_state *state = kalloc_data(sizeof(*state), Z_WAITOK | Z_ZERO);

		if (state != NULL) {
			hakios_sta_state(state);
			link.rssi = status == 1 ? state->bss.rssi : 0;
			link.noise = (uint16_t)(int16_t)-95;
			kfree_data(state, sizeof(*state));
		}
		post(EVENT_SSID_CHANGED, NULL, 0);
		post(EVENT_BSSID_CHANGED, NULL, 0);
		post(EVENT_LINK_CHANGED, &link, sizeof(link));
		break;
	}
	}
}

/* ---- the requests as they arrive --------------------------------------------------------------------- */

/*
 * How often each kind of request came and how it fared: said when the run ends (the driver calls the summary from its
 * stop timer), because the lines said along the way can be lost with the middle of a long log.
 */
static struct {
	int32_t type;
	bool set;
	unsigned times, answered;
	int last_error;
} kinds[128];
static unsigned kind_count;

static void
note(const struct apple80211req *request, bool is_set, int error)
{
	unsigned i;

	lck_mtx_lock(apple80211_lock);
	for (i = 0; i < kind_count && !(kinds[i].type == request->req_type && kinds[i].set == is_set); i++) {
	}
	if (i < sizeof(kinds) / sizeof(kinds[0])) {
		if (i == kind_count) {
			kinds[kind_count++] = (typeof(kinds[0])) { .type = request->req_type, .set = is_set };
		}
		kinds[i].times++;
		kinds[i].answered += error == 0;
		kinds[i].last_error = error != 0 ? error : kinds[i].last_error;
	}
	lck_mtx_unlock(apple80211_lock);
}

void
hakios_apple80211_summary(void)
{
	static bool said;

	if (said || apple80211_lock == NULL) {
		return;
	}
	said = true;
	for (unsigned i = 0; i < kind_count; i++) {
		printf("apple80211: in this run: %s %d (%s) %u times, answered %u times%s", kinds[i].set ? "set" : "get", kinds[i].type,
		    type_name(kinds[i].type), kinds[i].times, kinds[i].answered, kinds[i].last_error == 0 ? "\n" : "");
		if (kinds[i].last_error != 0) {
			printf("; the last refusal: %d%s\n", kinds[i].last_error, kinds[i].last_error == EOPNOTSUPP ? " (not built)" : "");
		}
	}
}

/*
 * v112d: the first request of a process (wifid starts ~40 s after the driver: v112c) gets the events it missed: power, and
 * the link if a network is joined, so a daemon that only listens after its start sees the state as an event too.
 */
static void
hello(int pid)
{
	static int seen[8];
	static unsigned seen_count;
	bool known = false, joined;
	struct hakios_sta_state *state;

	lck_mtx_lock(apple80211_lock);
	for (unsigned i = 0; i < seen_count && i < 8; i++) {
		known |= seen[i] == pid;
	}
	if (!known) {
		seen[seen_count++ % 8] = pid;
	}
	lck_mtx_unlock(apple80211_lock);
	if (known || !hakios_sta_present()) {
		return;
	}
	state = kalloc_data(sizeof(*state), Z_WAITOK | Z_ZERO);
	if (state == NULL) {
		return;
	}
	hakios_sta_state(state);
	joined = state->phase == HAKIOS_STA_JOINED;
	kfree_data(state, sizeof(*state));
	printf("apple80211: a new client (pid %d): power%s posted again\n", pid, joined ? " and link" : "");
	post(EVENT_POWER_CHANGED, NULL, 0);
	if (joined) {
		hakios_apple80211_event(HAKIOS_STA_LINK, 1);
	}
}

/* An Apple80211 request for the radio's interface, from the process that is running now. */
errno_t
hakios_apple80211_ioctl(u_long command, void *data)
{
	static unsigned said;
	struct apple80211req *request = data;
	char who[32] = "?", what[220] = "";
	bool is_set = command == SIOCSA80211;
	int error;

	if (command != SIOCSA80211 && command != SIOCGA80211) {
		return EOPNOTSUPP;
	}
	if (apple80211_lock == NULL) {
		return ENXIO;
	}
	proc_selfname(who, sizeof(who));
	error = is_set ? set(request, what, sizeof(what)) : get(request);
	note(request, is_set, error);
	hello(proc_selfpid());
	/* (a request that is repeated for ever is said a few hundred times) */
	if (said < 800) {
		said++;
		printf("apple80211: %s %s %d (%s), value %d, %u bytes%s: %s", who, is_set ? "sets" : "gets", request->req_type,
		    type_name(request->req_type), request->req_val, request->req_len, what, error == 0 ? "answered\n" : error ==
		    EOPNOTSUPP ? "REFUSED\n" : "");
		if (error != 0 && error != EOPNOTSUPP) {
			printf("error %d\n", error);
		}
	}
	return error;
}
