/*
 * HakiOS a80211 (draft, not built): en0, and what stands behind it.
 *
 * Ported from oosexgang/xnu-kernel-mtk-helio fa0e15f kernel/overlay/bsd/sys/hakios_net.h (MIT, per that tree's NOTICE).
 * Changes: package header ("hakios_net.h"), __BEGIN_DECLS for the C++ driver, the virtio link and hakios_net_init() removed
 * (no QEMU link on the tablet), hakios_net_has_ipv4() added for the driver's counters line (says yes/no, never the address).
 *
 * The network interface the system uses is made in HakiosNet.c with the kernel's own interface KPI: Ethernet as far as the
 * rest of the kernel and user space can tell. What carries the frames is a "link", a driver of its own that knows nothing
 * about interfaces: Mt6897WifiDrv.cpp here.
 *
 * A link driver
 *   - fills in a struct hakios_net_link and calls hakios_net_attach() once, when it is ready
 *     to carry frames (for a radio: when its firmware is up, or earlier with up = false);
 *   - hands every frame that arrives to hakios_net_input(): from its own thread, never from interrupt context, and
 *     never while holding a lock its transmit() takes;
 *   - says with hakios_net_link_state() when frames can pass and when they no longer can
 *     (for a radio: associated and the keys set). configd starts DHCP on that.
 * A frame is what goes over an Ethernet cable without the checksum at its end: destination,
 * source, type, payload; at most HAKIOS_NET_FRAME_MAX bytes. A radio whose frames are 802.11
 * converts in its driver (Mt6897WifiDrv.cpp: LLC/SNAP).
 */
#ifndef HAKIOS_NET_H
#define HAKIOS_NET_H

#ifdef KERNEL
#include <stdbool.h>
#include <stdint.h>
#include <sys/cdefs.h>
#include <sys/kpi_mbuf.h>

#define HAKIOS_NET_FRAME_MAX   1514

struct hakios_net_link {
	const char *    name;           /* for the log */
	uint8_t         address[6];     /* the interface's Ethernet address (never logged for a radio) */
	bool            wireless;       /* the interface is told to be Wi-Fi (its "subfamily"), which is how the
	                                 * network stack and configd tell a radio from a cable */
	bool            up;             /* frames can pass from the start (else: wait for hakios_net_link_state()) */
	/*
	 * Send one frame: a chain of mbufs, `length` bytes in all, the Ethernet header first. The
	 * packet stays the caller's: copy it (mbuf_copydata()). Returns false if it had to be dropped.
	 * Called by one thread at a time, never from interrupt context.
	 */
	bool            (*transmit)(mbuf_t packet, size_t length);
	/*
	 * Optional. Look whether frames have arrived and call hakios_net_input() for each; returns
	 * how many there were. NULL for a link with a thread of its own (Mt6897WifiDrv.cpp has one).
	 */
	unsigned        (*poll)(void);
};

__BEGIN_DECLS
/* Make en0 on top of that link (the structure must stay). One link, once: false if there is one already. */
bool hakios_net_attach(const struct hakios_net_link *link);
/* A frame has arrived. Copied; the buffer is the caller's again on return. */
void hakios_net_input(const uint8_t *frame, size_t length);
/* Frames can pass now / can no longer pass. */
void hakios_net_link_state(bool up);
/* en0 has an IPv4 address (for the driver's counters line: yes/no only). */
bool hakios_net_has_ipv4(void);
/* an Apple80211 request (SIOCGA80211, SIOCSA80211) for the interface of a radio: HakiosApple80211.c */
errno_t hakios_apple80211_ioctl(u_long command, void *data);
__END_DECLS
#endif /* KERNEL */

#endif /* HAKIOS_NET_H */
