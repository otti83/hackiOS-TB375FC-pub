/*
 * HakiOS a80211 (draft, not built): the station boundary.
 *
 * Ported from oosexgang/xnu-kernel-mtk-helio fa0e15f kernel/overlay/bsd/sys/hakios_sta.h (MIT, per that tree's NOTICE).
 * Changes for the TB375FC package build (a80211-port.md section 3):
 *   - lives in the device package (package/hakios_sta.h), included as "hakios_sta.h", not <sys/hakios_sta.h>;
 *   - the kernel-side prototypes are wrapped in __BEGIN_DECLS / __END_DECLS so Mt6897WifiDrv.cpp (C++) can call them;
 *   - hakios_sta_init() added: the locks are allocated explicitly (no LCK_*_DECLARE startup entries in package objects).
 * The structures and the ops table are unchanged, so hakios_sta.c's logic is unchanged.
 *
 * On one side whatever does the scanning and the joining with a radio: here Mt6897WifiDrv.cpp (MT6897 CONNSYS, soc7_0).
 * On the other whoever wants a network: the Apple80211 requests of the system's Wi-Fi side (HakiosApple80211.c), and the
 * driver's own standing join of the private test network (hwlan bit 0x2). Frames do not pass here, and neither does
 * "the link is up": those go through hakios_net.h, which the station side calls itself.
 *
 * Nothing but C's own types here: the station side is compiled as C++ outside XNU's bsd.
 */
#ifndef HAKIOS_STA_H
#define HAKIOS_STA_H

#include <stdbool.h>
#include <stdint.h>
#include <sys/cdefs.h>

#define HAKIOS_STA_ELEMENTS_MOST       1024

/* One access point, as a scan heard it. */
struct hakios_sta_bss {
	uint8_t bssid[6];
	uint8_t ssid[32], ssid_length;
	uint16_t frequency;                     /* MHz */
	int16_t rssi;                           /* dBm */
	uint16_t beacon_interval;               /* in units of 1024 microseconds */
	uint16_t capability;                    /* the beacon's capability field */
	uint32_t age_ms;                        /* how long ago it was last heard */
	uint16_t elements_length;               /* the beacon's information elements as received: who asks */
	uint8_t elements[HAKIOS_STA_ELEMENTS_MOST];    /* reads the network's protection out of them itself */
};

/* What to scan for. All zero: every channel, the radio's own way. */
struct hakios_sta_scan {
	uint8_t ssid[32], ssid_length;          /* ask for this network by name (a hidden one answers only then) */
	uint16_t frequencies[64], frequency_count;      /* only these channels */
	bool passive;                           /* only listen */
	uint16_t dwell_ms;                      /* on each channel; 0: the radio's own */
};

enum { HAKIOS_STA_OPEN, HAKIOS_STA_WPA2_PSK };

struct hakios_sta_join {
	uint8_t ssid[32], ssid_length;
	uint8_t bssid[6];                       /* all zero: the access point of that name heard best */
	int security;
	uint8_t pmk[32];                        /* WPA2 with a passphrase: the key made of the passphrase and the name ... */
	uint8_t passphrase[64], passphrase_length;      /* ... or, if this is not empty, the passphrase itself */
};

enum hakios_sta_phase { HAKIOS_STA_OFF, HAKIOS_STA_IDLE, HAKIOS_STA_SCANNING, HAKIOS_STA_JOINING, HAKIOS_STA_JOINED };

struct hakios_sta_state {
	enum hakios_sta_phase phase;
	struct hakios_sta_bss bss;             /* the network joined or being joined */
	int last_error;                         /* why the last join failed or the network was lost (an errno); 0: it was not */
};

#define HAKIOS_STA_CHANNEL_PASSIVE     1u      /* the radio may only listen there */
#define HAKIOS_STA_CHANNEL_RADAR       2u      /* ... and has to look out for radar */

struct hakios_sta_channel {
	uint16_t frequency;                     /* MHz */
	uint16_t flags;
};

/*
 * What the station side supplies. All but state() are called on one thread, one at a time, and
 * may take as long as the thing takes: scan() returns when the scan is over, join() when frames
 * can pass or it is known why not. Each gives 0 or an errno.
 */
struct hakios_sta_ops {
	int (*power)(bool on);                  /* off: leave the network, stop the radio; on: start it */
	int (*scan)(const struct hakios_sta_scan *what);
	void (*heard)(void (*each)(const struct hakios_sta_bss *bss, void *context), void *context);   /* by the last scan */
	int (*join)(const struct hakios_sta_join *what);
	int (*leave)(void);
	void (*state)(struct hakios_sta_state *state);         /* on any thread; does not sleep */
	unsigned (*channels)(struct hakios_sta_channel *channels, unsigned most);      /* what the radio may tune to */
	uint8_t address[6];
};

/* What happens, said to whoever listens (the Apple80211 side). */
enum hakios_sta_event {
	HAKIOS_STA_POWER,                      /* status: 1 on, 0 off */
	HAKIOS_STA_SCAN_DONE,                  /* status: 0, or the scan's errno */
	HAKIOS_STA_JOIN_DONE,                  /* status: 0, or the join's errno */
	HAKIOS_STA_LINK,                       /* status: 1 a network is joined, 0 it has been left when asked,
	                                         * an errno: it was lost (the access point showed us the door) */
};

#ifdef KERNEL
__BEGIN_DECLS
/* ---- set-up (HakiosNet.c calls it before en0 exists, so every ask below finds its lock) ---- */
void     hakios_sta_init(void);

/* ---- the station side ---- */
void     hakios_sta_attach(const struct hakios_sta_ops *ops);         /* NULL: it is going away (waits for a call under way) */
void     hakios_sta_lost(int error);                                   /* the network joined is gone by itself */
void     hakios_sta_forget(void);                                      /* wipe the standing / fallback / queued joins (v112) */

/* ---- who wants a network: each asks and returns; the outcome is an event. 0, or an errno ---- */
bool     hakios_sta_present(void);
int      hakios_sta_ask_power(bool on);
int      hakios_sta_ask_scan(const struct hakios_sta_scan *what);
int      hakios_sta_ask_join(const struct hakios_sta_join *what);
/* ... and joined again whenever the radio is turned on, until some other network is asked for */
int      hakios_sta_ask_join_standing(const struct hakios_sta_join *what);
int      hakios_sta_ask_leave(void);
bool     hakios_sta_busy(void);                                        /* something asked for is not over yet */
bool     hakios_sta_powered(void);
/* the `index`th access point the last scan heard: true, or false when there are not that many */
bool     hakios_sta_heard(unsigned index, struct hakios_sta_bss *bss);
void     hakios_sta_state(struct hakios_sta_state *state);
unsigned hakios_sta_channels(struct hakios_sta_channel *channels, unsigned most);
bool     hakios_sta_address(uint8_t *address);

/* ---- the listener: HakiosApple80211.c ---- */
void     hakios_apple80211_init(void);
void     hakios_apple80211_event(enum hakios_sta_event event, int status);
void     hakios_apple80211_summary(void);                              /* what was asked in this run, to the log */
__END_DECLS
#endif

#endif
