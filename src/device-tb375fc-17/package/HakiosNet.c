/*
 * HakiOS a80211 (draft, not built): en0, a network interface that is Ethernet as far as the rest of the
 * kernel and the system can tell, with a Wi-Fi subfamily and 802.11 media.
 *
 * Ported from oosexgang/xnu-kernel-mtk-helio fa0e15f kernel/overlay/bsd/dev/hakios_net.c (MIT, per that tree's NOTICE).
 * Changes for the TB375FC package build (a80211-port.md section 3):
 *   - package headers ("hakios_net.h", "hakios_sta.h", "hakios_wlan.h");
 *   - locks allocated in hakios_net_attach() instead of LCK_*_DECLARE; hakios_sta_init()/hakios_apple80211_init() called
 *     there too, before en0 can be asked anything;
 *   - the per-frame trace (net_trace / net_names: IP addresses and DNS names in the log) is removed: this project never
 *     logs addresses;
 *   - HakiosBluetoothAddress() is not called (no Bluetooth nub yet; MT6768 used Wi-Fi MAC + 1);
 *   - the virtio link and hakios_net_init() are gone;
 *   - the link state also sets/clears IFF_RUNNING (as UniXNU-sheng 9a69dc2 WifiNet.cpp post_link does);
 *   - hakios_wlan_log() (the one log helper of the a80211 files) lives here.
 * Compiled with the kernel's bsd compile record, like the original overlay file.
 *
 * The system expects its interfaces from IONetworkingFamily, which this kernel does not have; the BSD half of the kernel
 * does not need it. The interface is made with the kernel's own interface KPI, the way bsd/net/if_fake.c makes its "feth":
 * family Ethernet, the stock Ethernet framing and demultiplexing, one function that is given a frame to send and one call
 * to hand a frame that has arrived to the stack. The registry objects wifid and SystemConfiguration look for are made by
 * HakiosWLAN.cpp when en0 exists.
 */
#include <kern/clock.h>
#include <kern/locks.h>
#include <kern/thread.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <net/bpf.h>
#include <net/ethernet.h>
#include <net/if.h>
#include <net/if_ether.h>
#include <net/if_media.h>
#include <net/if_types.h>
#include <net/kpi_interface.h>
#include <netinet/in.h>
#include <pexpert/pexpert.h>
#include <stdarg.h>
#include <sys/kern_event.h>
#include <sys/kpi_mbuf.h>
#include <sys/proc.h>
#include <sys/socket.h>
#include <sys/sockio.h>
#include <sys/systm.h>
#include "hakios_net.h"
#include "hakios_sta.h"
#include "hakios_wlan.h"

static lck_grp_t *net_lck_grp;
static lck_mtx_t *net_tx_lock;
static const struct hakios_net_link *net_link;
static bool net_link_up;
static ifnet_t net_ifp;

/* What has gone through: said once a minute while anything moves (counts only). */
static struct {
	uint64_t sent, received, sent_bytes, received_bytes, dropped_out, dropped_in;
} net_count;

void
hakios_wlan_log(const char *format, ...)
{
	char line[256];
	va_list list;

	va_start(list, format);
	vsnprintf(line, sizeof(line), format, list);
	va_end(list);
	printf("%s", line);
}

/* ---- the interface -------------------------------------------------------------------------------- */

/* The stack has a frame to send (a chain of mbufs that starts with the Ethernet header). */
static errno_t
net_output(ifnet_t ifp, mbuf_t packet)
{
	size_t length = mbuf_pkthdr_len(packet);
	bool sent = false;

	if (length <= HAKIOS_NET_FRAME_MAX && net_link_up) {
		bpf_tap_out(ifp, DLT_EN10MB, packet, NULL, 0);
		lck_mtx_lock(net_tx_lock);
		sent = net_link->transmit(packet, length);
		lck_mtx_unlock(net_tx_lock);
	}
	if (sent) {
		net_count.sent++;
		net_count.sent_bytes += length;
		ifnet_stat_increment_out(ifp, 1, (uint32_t)length, 0);
	} else {
		net_count.dropped_out++;
		ifnet_stat_increment_out(ifp, 0, 0, 1);
	}
	mbuf_freem(packet);
	return 0;
}

/* A frame has arrived. */
void
hakios_net_input(const uint8_t *frame, size_t length)
{
	struct ifnet_stat_increment_param stats = { .packets_in = 1, .bytes_in = (uint32_t)length };
	unsigned int chunks = 1;
	mbuf_t packet = NULL;
	char *header;

	if (net_ifp == NULL || length < ETHER_HDR_LEN || length > HAKIOS_NET_FRAME_MAX ||
	    mbuf_allocpacket(MBUF_DONTWAIT, length, &chunks, &packet) != 0) {
		net_count.dropped_in++;
		return;
	}
	if (mbuf_copyback(packet, 0, length, frame, MBUF_DONTWAIT) != 0) {
		mbuf_freem(packet);
		net_count.dropped_in++;
		return;
	}
	/* as every Ethernet driver hands a frame up: the header noted and stepped over */
	header = mbuf_data(packet);
	mbuf_pkthdr_setrcvif(packet, net_ifp);
	mbuf_pkthdr_setheader(packet, header);
	mbuf_pkthdr_adjustlen(packet, -ETHER_HDR_LEN);
	mbuf_setdata(packet, header + ETHER_HDR_LEN, length - ETHER_HDR_LEN);
	/* (the DHCP client's ARP check reads the router's answers through /dev/bpf: every frame is tapped, header included;
	 * UniXNU evb10 on 21H461: without the tap the "busy" spinner stayed 64 s) */
	bpf_tap_in(net_ifp, DLT_EN10MB, packet, header, ETHER_HDR_LEN);
	net_count.received++;
	net_count.received_bytes += length;
	ifnet_input(net_ifp, packet, &stats);
}

static unsigned net_ioctls_said;

static errno_t
net_ioctl(ifnet_t ifp, u_long command, void *data)
{
	/* (a radio says it is one here too: IO80211.framework lists the interfaces whose media is 802.11, and drops an
	 * interface that answers EPWROFF: so the answer is the same whether the radio is on or not) */
	const int media[] = { (net_link->wireless ? IFM_IEEE80211 : IFM_ETHER) | IFM_AUTO };
	struct ifreq *request = data;
	struct ifmediareq *media_request = data;
	user_addr_t list;
	errno_t error = 0;

	if (net_link->wireless && net_ioctls_said < 80) {
		char who[32] = "?";

		/* (while the system's Wi-Fi side is being got to talk to this: who asks the interface what) */
		proc_selfname(who, sizeof(who));
		if (strcmp(who, "configd") != 0) {
			net_ioctls_said++;
			printf("net: en0 is asked %#lx by %s\n", command, who);
		}
	}
	switch (command) {
	case SIOCSIFADDR:
		ifnet_set_flags(ifp, IFF_UP, IFF_UP);
		break;
	case SIOCSIFFLAGS:
		/* running whenever it is up and the link is there */
		ifnet_set_flags(ifp, (ifnet_flags(ifp) & IFF_UP) && net_link_up ? IFF_RUNNING : 0, IFF_RUNNING);
		break;
	case SIOCGIFMEDIA32:
	case SIOCGIFMEDIA64:
		/* what configd asks to learn whether the cable is in */
		list = command == SIOCGIFMEDIA64 ? ((struct ifmediareq64 *)media_request)->ifmu_ulist :
		    CAST_USER_ADDR_T(((struct ifmediareq32 *)media_request)->ifmu_ulist);
		media_request->ifm_active = media_request->ifm_current = media[0];
		media_request->ifm_mask = 0;
		media_request->ifm_status = IFM_AVALID | (net_link_up ? IFM_ACTIVE : 0);
		if (list != USER_ADDR_NULL && media_request->ifm_count > 0) {
			error = copyout(media, list, sizeof(media));
		}
		media_request->ifm_count = 1;
		break;
	case SIOCGIFDEVMTU:
		request->ifr_devmtu.ifdm_current = ifnet_mtu(ifp);
		request->ifr_devmtu.ifdm_max = ETHERMTU;
		request->ifr_devmtu.ifdm_min = IF_MINMTU;
		break;
	case SIOCSIFMTU:
		error = request->ifr_mtu > ETHERMTU || request->ifr_mtu < IF_MINMTU ? EINVAL : ifnet_set_mtu(ifp, request->ifr_mtu);
		break;
	case SIOCADDMULTI:
	case SIOCDELMULTI:
		break;                          /* the radio's RX filter passes every multicast already (CE 0x0a ALL_MULTICAST) */
	default:
		/* what the system's Wi-Fi side asks of a radio's interface: HakiosApple80211.c */
		error = net_link->wireless ? hakios_apple80211_ioctl(command, data) : EOPNOTSUPP;
		break;
	}
	return error;
}

/* Tell whoever listens for kernel events (configd does) that the link is up, or down. */
static void
net_link_event(ifnet_t ifp, uint32_t code)
{
	_Alignas(struct kern_event_msg) char message[sizeof(struct kern_event_msg) + sizeof(struct net_event_data)] = { 0 };
	struct kern_event_msg *header = (struct kern_event_msg *)message;
	struct net_event_data *about = (struct net_event_data *)(header + 1);

	header->total_size = sizeof(message);
	header->vendor_code = KEV_VENDOR_APPLE;
	header->kev_class = KEV_NETWORK_CLASS;
	header->kev_subclass = KEV_DL_SUBCLASS;
	header->event_code = code;
	about->if_family = ifnet_family(ifp);
	about->if_unit = ifnet_unit(ifp);
	strlcpy(about->if_name, ifnet_name(ifp), IFNAMSIZ);
	ifnet_event(ifp, header);
}

void
hakios_net_link_state(bool up)
{
	if (net_ifp == NULL || up == net_link_up) {
		return;
	}
	net_link_up = up;
	ifnet_set_flags(net_ifp, up && (ifnet_flags(net_ifp) & IFF_UP) ? IFF_RUNNING : 0, IFF_RUNNING);
	printf("net: the link (%s) is %s\n", net_link->name, up ? "up" : "down");
	net_link_event(net_ifp, up ? KEV_DL_LINK_ON : KEV_DL_LINK_OFF);
}

bool
hakios_net_has_ipv4(void)
{
	ifaddr_t *list = NULL;
	bool has = false;

	if (net_ifp != NULL && ifnet_get_address_list_family(net_ifp, &list, AF_INET) == 0 && list != NULL) {
		has = list[0] != NULL;
		ifnet_free_address_list(list);
	}
	return has;
}

/* The interface's own thread: for a link that wants to be asked, and for the minute's line in the log. */
static void
net_thread(__unused void *parameter, __unused wait_result_t result)
{
	uint64_t said = 0, total;
	unsigned quiet = 0;

	for (unsigned tick = 1;; tick++) {
		const bool polled = net_link->poll != NULL;

		quiet = polled && net_link->poll() ? 0 : quiet + 1;
		/* about once a minute, if anything has moved since */
		total = net_count.sent + net_count.received + net_count.dropped_out + net_count.dropped_in;
		if ((polled ? tick % 8192 == 0 : tick % 60 == 0) && total != said) {
			said = total;
			printf("net: so far %llu frames sent (%llu bytes), %llu received (%llu bytes); dropped: %llu out, %llu in; IPv4 %s\n",
			    net_count.sent, net_count.sent_bytes, net_count.received, net_count.received_bytes,
			    net_count.dropped_out, net_count.dropped_in, hakios_net_has_ipv4() ? "yes" : "no");
		}
		/* (no poll: one pass a second, for the line alone) */
		delay_for_interval(!polled ? 1000 : quiet < 100 ? 2 : 10, NSEC_PER_MSEC);
	}
}

bool
hakios_net_attach(const struct hakios_net_link *link)
{
	struct ifnet_init_eparams init = {
		.ver = IFNET_INIT_CURRENT_VERSION,
		.len = sizeof(init),
		/*
		 * The simple model: every frame straight to net_output(). And no Skywalk "nexus" made for
		 * the interface by itself (the ABI note: legacy ifnet + NX_NOAUTO is what 17.7.11's framework accepts).
		 */
		.flags = IFNET_INIT_LEGACY | IFNET_INIT_NX_NOAUTO,
		.uniqueid = "hakios-en0",
		.uniqueid_len = 11,
		.name = "en",
		.unit = 0,
		.family = IFNET_FAMILY_ETHERNET,
		.subfamily = link->wireless ? IFNET_SUBFAMILY_WIFI : IFNET_SUBFAMILY_ANY,
		.type = IFT_ETHER,
		.output = net_output,
		.demux = ether_demux,
		.add_proto = ether_add_proto,
		.del_proto = ether_del_proto,
		.check_multi = ether_check_multi,
		.framer_extended = ether_frameout_extended,
		.ioctl = net_ioctl,
		.broadcast_addr = etherbroadcastaddr,
		.broadcast_len = ETHER_ADDR_LEN,
	};
	const uint8_t *address = link->address;
	ifnet_t ifp = NULL;
	thread_t thread;
	errno_t error;

	if (net_tx_lock == NULL) {
		net_lck_grp = lck_grp_alloc_init("hakios-net", LCK_GRP_ATTR_NULL);
		net_tx_lock = lck_mtx_alloc_init(net_lck_grp, LCK_ATTR_NULL);
	}
	hakios_sta_init();
	hakios_apple80211_init();
	if (net_link != NULL) {
		printf("net: en0 is on %s already; %s is not attached\n", net_link->name, link->name);
		return false;
	}
	net_link = link;
	net_link_up = link->up;
	error = ifnet_allocate_extended(&init, &ifp);
	if (error != 0) {
		printf("net: the interface cannot be made: error %d\n", error);
		net_link = NULL;
		return false;
	}
	ifnet_set_capabilities_enabled(ifp, 0, -1);
	ifnet_set_addrlen(ifp, ETHER_ADDR_LEN);
	ifnet_set_baudrate(ifp, 54 * 1000 * 1000);     /* (legacy OFDM rates only, a80211-port.md section 2.6) */
	ifnet_set_mtu(ifp, ETHERMTU);
	ifnet_set_flags(ifp, IFF_BROADCAST | IFF_MULTICAST | IFF_SIMPLEX, 0xffff);
	ifnet_set_hdrlen(ifp, ETHER_HDR_LEN);
	ifnet_set_offload(ifp, 0);
	error = ifnet_attach(ifp, NULL);
	if (error != 0) {
		printf("net: the interface cannot be attached: error %d\n", error);
		ifnet_release(ifp);
		net_link = NULL;
		return false;
	}
	ifnet_set_lladdr(ifp, address, ETHER_ADDR_LEN);
	bpfattach(ifp, DLT_EN10MB, ETHER_HDR_LEN);
	net_ifp = ifp;
	if (net_link_up) {
		net_link_event(ifp, KEV_DL_LINK_ON);
	}
	if (link->wireless) {
		/* (a radio's address is the tablet's own: not for the log; the system's Wi-Fi side finds the interface by a service) */
		printf("net: en0 attached on %s (a radio), link %s\n", link->name, net_link_up ? "up" : "down");
		HakiosWLANStart("en0", address);
	} else {
		printf("net: en0 attached on %s, link %s\n", link->name, net_link_up ? "up" : "down");
	}
	if (kernel_thread_start(net_thread, NULL, &thread) == KERN_SUCCESS) {
		thread_deallocate(thread);
	}
	return true;
}
