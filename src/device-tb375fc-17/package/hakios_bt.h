/*
 * HakiOS btk (DRAFT: not built, not run): the glue between the Bluetooth kernel pieces. Own code.
 *   - Mt6897BtDrv.cpp       the MT6897 BGF/BEIF controller as a persistent H4 device (hbtd=<bits>), one worker thread
 *   - HakiosBtTransport.c   UART.SK: kern_control com.apple.uart.sk.bluetooth + Skywalk kernel pipe (port of QcaBluetooth
 *                           src/qbt_transport.c, APSL-2.0); bluetoothd's side of the byte stream
 *   - HakiosBluetooth.cpp   the IOService named "bluetooth" with local-mac-address (late-registered classes)
 * Design: btk-design.md (next to these files).
 */
#ifndef HAKIOS_BT_H
#define HAKIOS_BT_H

#include <stdbool.h>
#include <stdint.h>
#include <sys/cdefs.h>

__BEGIN_DECLS

/* ---- HakiosBtTransport.c (was qbt_transport.h, QcaBluetooth; renamed qbt_ -> hbt_) ------------------------------------- */
struct hbt_transport_ops {
	void *context;
	void (*wake)(void *);           /* something for the worker: TX bytes, a ring appeared/vanished, a power request */
	int (*power)(void *, bool);     /* queue a power transition on the worker; never call back inline */
};
/* [0] power requests, [1] boot-state reads, [2] control connects, [3] channel creations */
extern volatile uint32_t hbt_transport_activity[4];
int hbt_transport_init(const struct hbt_transport_ops *ops);
/* ctl_register of com.apple.uart.sk.bluetooth, once; the I/O status stays "pending" (EAGAIN) until a power result */
int hbt_transport_register(void);
/* 0 = controller up (registers the control if not yet), else errno; firmware = a short label for kern.hbt_firmware */
void hbt_transport_power_result(bool enabled, int error, const char *firmware, uint32_t speed);
/* controller -> host bytes; returns the bytes taken (all of them, discarded, while no client RX ring exists) */
uint32_t hbt_transport_receive(const uint8_t *data, uint32_t n);
uint32_t hbt_transport_tx_pending(void);
/* host -> controller bytes (a byte stream: bluetoothd splits one H4 packet over slots of the slot size) */
uint32_t hbt_transport_tx_take(uint8_t *data, uint32_t max);
/* a client is connected, both rings exist and the controller is up */
bool hbt_transport_active(void);
/* bumped on every client disconnect (the worker drops its half-assembled host frame when this changes) */
uint32_t hbt_transport_session(void);

/* ---- HakiosBluetooth.cpp ------------------------------------------------------------------------------------------------- */
/* registers the late classes (once) and publishes IOService "bluetooth" under the platform expert; idempotent */
bool HakiosBluetoothNode(bool transport_encoding_h4bc);
/* sets / replaces local-mac-address (6 bytes, never logged) on the service; may come before or after the node */
void HakiosBluetoothAddress(const uint8_t address[6]);

/* ---- Mt6897BtDrv.cpp (called from Mt6897ConnsysProbe.cpp) ------------------------------------------------------------------ */
void mt6897_bt_drv_early(void);                 /* late-probe time: address + IOService (+ control if hbtd bit EARLY) */
bool mt6897_bt_drv_start(unsigned radios);      /* CONNSYS thread: ADD .. WMT on, Reset, version; then the worker */

__END_DECLS

#endif
