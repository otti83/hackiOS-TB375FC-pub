/*
 * HakiOS a80211 (draft, not built): what stands between the two sides of the station boundary (hakios_sta.h).
 *
 * Ported from oosexgang/xnu-kernel-mtk-helio fa0e15f kernel/overlay/bsd/dev/hakios_sta.c (MIT, per that tree's NOTICE).
 * The logic is unchanged. Changes for the TB375FC package build (a80211-port.md section 3):
 *   - includes: "hakios_sta.h" / "hakios_wlan.h" from the package instead of <sys/hakios_sta.h> / <sys/hakios_input.h>;
 *   - hakios_wifi_tell() (the MT6768 loader log) -> hakios_wlan_log() (kernel log);
 *   - LCK_GRP_DECLARE / LCK_MTX_DECLARE -> hakios_sta_init() with lck_grp_alloc_init / lck_mtx_alloc_init (HakiosNet.c calls
 *     it before en0 exists, so every hakios_sta_ask_*() from an ioctl finds the lock).
 * Compiled with the kernel's bsd compile record (bsd_init.o.json: KERNEL, BSD_KERNEL_PRIVATE, -I xnu-work/bsd), so the
 * headers below are the ones the original overlay file was built with.
 *
 * Whoever wants a network asks from wherever it happens to be: an ioctl of wifid's, the driver's standing join. The station
 * side wants to be called by one thread, one call at a time, and a scan or a join takes seconds. So what is asked for is
 * noted here and done by a thread of this file's; the asker returns at once and hears the outcome as an event. One request
 * of each kind can wait: a second scan asked for while the first has not begun replaces it, as does a second join.
 *
 * What the last scan heard is kept here, so that it can be read without entering the station side, and so is the list of
 * channels.
 *
 * A standing request (the driver's own join of the private test network, hwlan bit 0x2) is joined at the start, and
 * again whenever the radio is turned back on (Settings' switch), until somebody asks for another network. If that other
 * network cannot be joined (a wrong passphrase), the standing one is joined again.
 */
#include <kern/kalloc.h>
#include <kern/locks.h>
#include <kern/sched_prim.h>
#include <kern/thread.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <sys/errno.h>
#include <sys/systm.h>
#include "hakios_sta.h"
#include "hakios_wlan.h"

extern void thread_set_thread_name(thread_t thread, const char *name);

#define HEARD_MOST      128
#define CHANNELS_MOST   96

static lck_grp_t *sta_lock_group;
static lck_mtx_t *sta_lock;

static const struct hakios_sta_ops *sta_ops;   /* the station side, while there is one */
static bool sta_thread_made;
static bool sta_calls;                          /* the thread is in a call of the station side's */
static unsigned sta_reads;                      /* ... and so many others are in its state() */
static bool sta_on;                             /* the radio's power, as last asked for */

/* what has been asked for and not begun */
static bool asked_power, asked_power_on, asked_scan, asked_join, asked_leave;
static struct hakios_sta_scan asked_scan_what;
static struct hakios_sta_join asked_join_what;
static struct hakios_sta_join standing;        /* the network joined whenever the radio comes on (ssid_length 0: none) */
static struct hakios_sta_join fallback;        /* ... as it was before a join that has not come through yet */

static struct hakios_sta_bss *heard;           /* by the last scan that came to an end */
static unsigned heard_count;
static struct hakios_sta_channel channels[CHANNELS_MOST];
static unsigned channel_count;

void
hakios_sta_init(void)
{
	if (sta_lock != NULL) {
		return;
	}
	sta_lock_group = lck_grp_alloc_init("hakios-sta", LCK_GRP_ATTR_NULL);
	sta_lock = lck_mtx_alloc_init(sta_lock_group, LCK_ATTR_NULL);
}

static void
heard_one(const struct hakios_sta_bss *bss, __unused void *context)
{
	/* (only the thread writes the list, and it reads the count without the lock) */
	if (heard_count < HEARD_MOST) {
		lck_mtx_lock(sta_lock);
		heard[heard_count++] = *bss;
		lck_mtx_unlock(sta_lock);
	}
}

static void
sta_runs(__unused void *parameter, __unused wait_result_t result)
{
	static struct hakios_sta_scan scan;
	static struct hakios_sta_join join;

	for (;;) {
		const struct hakios_sta_ops *ops;
		bool power = false, power_on = false, leave = false, do_join = false, do_scan = false;
		int error = 0;

		lck_mtx_lock(sta_lock);
		while (sta_ops == NULL || !(asked_power || asked_leave || asked_join || asked_scan)) {
			lck_mtx_sleep(sta_lock, LCK_SLEEP_DEFAULT, (event_t)&sta_ops, THREAD_UNINT);
		}
		ops = sta_ops;
		/* one thing at a time, in the order that makes sense when several wait */
		if (asked_power) {
			power = true;
			power_on = asked_power_on;
			asked_power = false;
		} else if (asked_leave) {
			leave = true;
			asked_leave = false;
		} else if (asked_join) {
			do_join = true;
			join = asked_join_what;
			bzero(&asked_join_what, sizeof(asked_join_what));
			asked_join = false;
		} else {
			do_scan = true;
			scan = asked_scan_what;
			asked_scan = false;
		}
		sta_calls = true;
		lck_mtx_unlock(sta_lock);

		if (power) {
			struct hakios_sta_state *state = kalloc_data(sizeof(*state), Z_WAITOK | Z_ZERO);
			bool was_joined = false;

			if (state != NULL) {
				ops->state(state);
				was_joined = state->phase == HAKIOS_STA_JOINED;
				kfree_data(state, sizeof(*state));
			}
			error = ops->power(power_on);
			if (!power_on && was_joined) {
				hakios_apple80211_event(HAKIOS_STA_LINK, 0);
			}
			hakios_apple80211_event(HAKIOS_STA_POWER, error == 0 ? power_on : !power_on);
			lck_mtx_lock(sta_lock);
			if (error == 0 && power_on && standing.ssid_length != 0 && !asked_join) {
				asked_join_what = standing;
				asked_join = true;
			}
			lck_mtx_unlock(sta_lock);
		} else if (leave) {
			ops->leave();
			hakios_apple80211_event(HAKIOS_STA_LINK, 0);
		} else if (do_join) {
			error = ops->join(&join);
			memset_s(&join, sizeof(join), 0, sizeof(join));         /* (a80211: the key material, not optimised away) */
			hakios_apple80211_event(HAKIOS_STA_JOIN_DONE, error);
			if (error == 0) {
				hakios_apple80211_event(HAKIOS_STA_LINK, 1);
			}
			/* a join that did not come through (a wrong passphrase) leaves things as they were: the standing network again */
			lck_mtx_lock(sta_lock);
			if (error != 0 && fallback.ssid_length != 0 && !asked_join && !asked_leave && !asked_power) {
				standing = asked_join_what = fallback;
				asked_join = true;
			}
			bzero(&fallback, sizeof(fallback));
			lck_mtx_unlock(sta_lock);
		} else if (do_scan) {
			error = ops->scan(&scan);
			lck_mtx_lock(sta_lock);
			heard_count = 0;
			lck_mtx_unlock(sta_lock);
			ops->heard(heard_one, NULL);
			hakios_apple80211_event(HAKIOS_STA_SCAN_DONE, error);
		}

		lck_mtx_lock(sta_lock);
		sta_calls = false;
		lck_mtx_unlock(sta_lock);
		thread_wakeup((event_t)&sta_calls);
	}
}

/* ---- the station side ---------------------------------------------------------------------------------- */

void
hakios_sta_attach(const struct hakios_sta_ops *ops)
{
	thread_t thread;

	hakios_sta_init();
	if (ops == NULL) {
		lck_mtx_lock(sta_lock);
		sta_ops = NULL;
		asked_power = asked_scan = asked_join = asked_leave = false;
		while (sta_calls || sta_reads != 0) {
			lck_mtx_sleep(sta_lock, LCK_SLEEP_DEFAULT, (event_t)&sta_calls, THREAD_UNINT);
		}
		heard_count = channel_count = 0;
		lck_mtx_unlock(sta_lock);
		return;
	}
	if (heard == NULL) {
		heard = kalloc_data(HEARD_MOST * sizeof(*heard), Z_WAITOK | Z_ZERO);
	}
	if (heard == NULL) {
		hakios_wlan_log("wifi: no memory for what a scan hears: nobody can ask the radio for a network\n");
		return;
	}
	if (!sta_thread_made) {
		if (kernel_thread_start(sta_runs, NULL, &thread) != KERN_SUCCESS) {
			hakios_wlan_log("wifi: no thread for the station: nobody can ask the radio for a network\n");
			return;
		}
		thread_set_thread_name(thread, "wifi-station");
		thread_deallocate(thread);
		sta_thread_made = true;
	}
	channel_count = ops->channels(channels, CHANNELS_MOST);
	if (channel_count > CHANNELS_MOST) {
		channel_count = CHANNELS_MOST;  /* (what the driver says is held to the list's room) */
	}
	lck_mtx_lock(sta_lock);
	sta_ops = ops;
	sta_on = true;
	lck_mtx_unlock(sta_lock);
	thread_wakeup((event_t)&sta_ops);
	hakios_apple80211_event(HAKIOS_STA_POWER, 1);
}

/* v112 (reviewer): the driver's stop forgets every join held here -- the standing one (its PMK), the fallback and a join asked
 * for and not begun -- without waiting for a call under way (that call's own copy is wiped when it returns). */
void
hakios_sta_forget(void)
{
	if (sta_lock == NULL) {
		return;
	}
	lck_mtx_lock(sta_lock);
	asked_join = false;
	memset_s(&asked_join_what, sizeof(asked_join_what), 0, sizeof(asked_join_what));
	memset_s(&standing, sizeof(standing), 0, sizeof(standing));
	memset_s(&fallback, sizeof(fallback), 0, sizeof(fallback));
	lck_mtx_unlock(sta_lock);
}

void
hakios_sta_lost(int error)
{
	hakios_apple80211_event(HAKIOS_STA_LINK, error != 0 ? error : ECONNRESET);
	/*
	 * v112d: a network that was lost by itself is joined again if it is the standing one (v112c: the standing join was lost
	 * at 68 s, before configd even started at ~83 s, and nothing asked for it again). Once per loss; a join that fails
	 * leaves it at that until the radio is switched on again or another loss comes.
	 */
	if (sta_lock == NULL) {
		return;
	}
	lck_mtx_lock(sta_lock);
	if (sta_ops != NULL && sta_on && standing.ssid_length != 0 && !asked_join && !asked_leave) {
		asked_join_what = standing;
		asked_join = true;
	}
	lck_mtx_unlock(sta_lock);
	thread_wakeup((event_t)&sta_ops);
}

/* ---- who wants a network ------------------------------------------------------------------------------- */

bool
hakios_sta_present(void)
{
	return sta_ops != NULL;
}

bool
hakios_sta_powered(void)
{
	return sta_ops != NULL && sta_on;
}

bool
hakios_sta_busy(void)
{
	bool busy;

	if (sta_lock == NULL) {
		return false;
	}
	lck_mtx_lock(sta_lock);
	busy = sta_ops != NULL && (sta_calls || asked_power || asked_leave || asked_join || asked_scan);
	lck_mtx_unlock(sta_lock);
	return busy;
}

int
hakios_sta_ask_power(bool on)
{
	if (sta_lock == NULL) {
		return ENXIO;
	}
	lck_mtx_lock(sta_lock);
	if (sta_ops == NULL) {
		lck_mtx_unlock(sta_lock);
		return ENXIO;
	}
	sta_on = on;
	asked_power = true;
	asked_power_on = on;
	if (!on) {
		asked_scan = asked_join = asked_leave = false;
	}
	lck_mtx_unlock(sta_lock);
	thread_wakeup((event_t)&sta_ops);
	return 0;
}

int
hakios_sta_ask_scan(const struct hakios_sta_scan *what)
{
	if (sta_lock == NULL) {
		return ENXIO;
	}
	lck_mtx_lock(sta_lock);
	if (sta_ops == NULL || !sta_on) {
		lck_mtx_unlock(sta_lock);
		return sta_ops == NULL ? ENXIO : ENETDOWN;
	}
	asked_scan_what = *what;
	asked_scan = true;
	lck_mtx_unlock(sta_lock);
	thread_wakeup((event_t)&sta_ops);
	return 0;
}

int
hakios_sta_ask_join_standing(const struct hakios_sta_join *what)
{
	int error = hakios_sta_ask_join(what);

	if (sta_lock == NULL) {
		return error;
	}
	lck_mtx_lock(sta_lock);
	if (error == 0) {
		standing = *what;
	}
	lck_mtx_unlock(sta_lock);
	return error;
}

int
hakios_sta_ask_join(const struct hakios_sta_join *what)
{
	if (sta_lock == NULL) {
		return ENXIO;
	}
	lck_mtx_lock(sta_lock);
	if (sta_ops == NULL || !sta_on) {
		lck_mtx_unlock(sta_lock);
		return sta_ops == NULL ? ENXIO : ENETDOWN;
	}
	if (standing.ssid_length != 0) {
		fallback = standing;
	}
	bzero(&standing, sizeof(standing));     /* (whoever asks for a network now has the say) */
	asked_join_what = *what;
	asked_join = true;
	asked_leave = false;
	lck_mtx_unlock(sta_lock);
	thread_wakeup((event_t)&sta_ops);
	return 0;
}

int
hakios_sta_ask_leave(void)
{
	if (sta_lock == NULL) {
		return ENXIO;
	}
	lck_mtx_lock(sta_lock);
	if (sta_ops == NULL) {
		lck_mtx_unlock(sta_lock);
		return ENXIO;
	}
	asked_leave = true;
	asked_join = false;
	memset_s(&asked_join_what, sizeof(asked_join_what), 0, sizeof(asked_join_what));
	memset_s(&fallback, sizeof(fallback), 0, sizeof(fallback));
	lck_mtx_unlock(sta_lock);
	thread_wakeup((event_t)&sta_ops);
	return 0;
}

bool
hakios_sta_heard(unsigned index, struct hakios_sta_bss *bss)
{
	bool there;

	if (sta_lock == NULL) {
		return false;
	}
	lck_mtx_lock(sta_lock);
	if ((there = index < heard_count)) {
		*bss = heard[index];
	}
	lck_mtx_unlock(sta_lock);
	return there;
}

void
hakios_sta_state(struct hakios_sta_state *state)
{
	const struct hakios_sta_ops *ops;

	bzero(state, sizeof(*state));
	if (sta_lock == NULL) {
		return;
	}
	lck_mtx_lock(sta_lock);
	if ((ops = sta_ops) != NULL) {
		sta_reads++;
	}
	lck_mtx_unlock(sta_lock);
	if (ops != NULL) {
		ops->state(state);
		lck_mtx_lock(sta_lock);
		sta_reads--;
		lck_mtx_unlock(sta_lock);
		thread_wakeup((event_t)&sta_calls);
	}
}

unsigned
hakios_sta_channels(struct hakios_sta_channel *out, unsigned most)
{
	unsigned count;

	if (sta_lock == NULL) {
		return 0;
	}
	lck_mtx_lock(sta_lock);
	count = channel_count < most ? channel_count : most;
	memcpy(out, channels, count * sizeof(*out));
	lck_mtx_unlock(sta_lock);
	return count;
}

bool
hakios_sta_address(uint8_t *address)
{
	const struct hakios_sta_ops *ops = sta_ops;

	if (ops != NULL) {
		memcpy(address, ops->address, 6);
	}
	return ops != NULL;
}
