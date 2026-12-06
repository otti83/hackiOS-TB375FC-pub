/*
 * HakiOS a80211 (draft, not built): the glue between the C files (HakiosSta.c, HakiosNet.c,
 * HakiosApple80211.c), the IOKit file (HakiosWLAN.cpp) and the driver (Mt6897WifiDrv.cpp). Own code.
 */
#ifndef HAKIOS_WLAN_H
#define HAKIOS_WLAN_H

#include <stdbool.h>
#include <stdint.h>
#include <sys/cdefs.h>

__BEGIN_DECLS
/* HakiosWLAN.cpp: the registry entries wifid and SystemConfiguration look for (late classes, registered on first use),
 * and IONetworkStack for configd's interface namer. Once, when en0 exists. */
void HakiosWLANStart(const char *interface, const uint8_t *address);
/* HakiosWLAN.cpp: /chosen mac-address-wifi0 and /arm-io/wlan local-mac-address in the device-tree plane (MobileGestalt's
 * WifiAddressData / wifi capability under vmm-present). No class registration, no hardware: safe at late-probe time. */
void HakiosWLANPublishMac(const uint8_t *address);

/* HakiosNet.c: one line to the kernel log (console -> pmsg ring). Never with an address, an SSID or a key in it. */
void hakios_wlan_log(const char *format, ...) __printflike(1, 2);

/* Mt6897WifiDrv.cpp: hwlan=<bits> (a80211-port.md section 4.4). */
void mt6897_wifi_drv_early(void);      /* late-probe time: MAC from the linked calibration data -> HakiosWLANPublishMac */
bool mt6897_wifi_drv_start(void);      /* CONNSYS thread, after a clean ROM step: en0, firmware, station, poll thread */
__END_DECLS

#endif
