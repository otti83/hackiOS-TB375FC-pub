// HakiOS btk (DRAFT: not built, not run): the Bluetooth controller as bluetoothd 17.7.11 looks for it in the
// registry. Compiled LATE (build-tb375fc-legacy-display.py compile_object(..., late=True)): its metaclass is registered by
// hakios_bt_register() between OSMetaClass::preModLoad and postModLoad, as HakiosWLAN.cpp / Tb375fcBattery.cpp do (the early
// registration of package classes left them unregistered, v18).
//
// Source: oosexgang/xnu-kernel-mtk-helio kernel/overlay/iokit/Kernel/HakiosBluetooth.cpp (MIT, per NOTICE; 16.5, MT6768):
// the class, the service name "bluetooth" under the platform expert, local-mac-address set whenever the address is known.
// Changed: late registration (HakiosWLAN.cpp pattern), the address is given whole (the "Wi-Fi + 1" rule moved to
// Mt6897BtDrv.cpp, which also has other sources), optional transport-encoding.
// What bluetoothd 17.7.11 reads (notes/wireless/bluetoothd-17-bridge.md section 1.3), all UNVERIFIED on the device:
//   - IOServiceNameMatching("marconi-bt"), then "bluetooth" (FindLocalMacAddress 0x10009992c, transport 0x10015fd64);
//   - local-mac-address (OSData, 6 bytes) on the service itself (0x10009abc0);
//   - transport-encoding (u32 LE) optional: absent = 3 (H4BC) (0x10015fd98). Set to 3 only with hbtd bit TENC;
//   - transport-speed absent (bluetoothd then uses 2,400,000; nothing is clocked by it here).
// MobileBluetooth's BTSessionAttach (Settings) also needs this service on 16.5 ("BluetoothManager attach error 9").
// The address is never logged.
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <libkern/c++/OSData.h>
#include <mach/kmod.h>
#include "hakios_bt.h"

extern "C" kmod_info_t g_kernel_kmod_info;
extern "C" void hakios_bt_static_init(void) __asm__("__GLOBAL__sub_I_HakiosBluetooth.cpp");

class HakiosBluetooth : public IOService
{
	OSDeclareDefaultStructors(HakiosBluetooth);
};
OSDefineMetaClassAndStructors(HakiosBluetooth, IOService);

namespace {

int gRegistered;                // 0 not yet, 1 registered, -1 failed
HakiosBluetooth *gNode;
uint8_t gAddress[6];
bool gHaveAddress;
IOLock *gLock;                  // the node / address pair (early thread vs CONNSYS thread)

bool hakios_bt_register()
{
	if (gRegistered) {
		return gRegistered > 0;
	}
	void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
	if (!handle) {
		gRegistered = -1;
		IOLog("K-btreg preModLoad failed: no bluetooth service\n");
		return false;
	}
	hakios_bt_static_init();
	gRegistered = OSMetaClass::postModLoad(handle) ? -1 : 1;
	IOLog("K-btreg class %s\n", gRegistered > 0 ? "registered" : "NOT registered (postModLoad)");
	return gRegistered > 0;
}

void publish_address_locked()
{
	if (gNode == nullptr || !gHaveAddress) {
		return;
	}
	if (OSData *data = OSData::withBytes(gAddress, 6)) {
		gNode->setProperty("local-mac-address", data);        // what bluetoothd's FindLocalMacAddress reads
		data->release();
		IOLog("K-btreg local-mac-address set (value not logged)\n");
	}
}

bool lock()
{
	// (first use is from mt6897_bt_drv_early on the late-probe path, single-threaded; later users find it allocated)
	if (gLock == nullptr) {
		gLock = IOLockAlloc();
	}
	if (gLock == nullptr) {
		return false;
	}
	IOLockLock(gLock);
	return true;
}

}  // namespace

extern "C" void HakiosBluetoothAddress(const uint8_t address[6])
{
	if (!lock()) {
		return;
	}
	memcpy(gAddress, address, 6);
	gHaveAddress = true;
	publish_address_locked();
	IOLockUnlock(gLock);
}

extern "C" bool HakiosBluetoothNode(bool transport_encoding_h4bc)
{
	if (!lock()) {
		return false;
	}
	if (gNode != nullptr) {
		IOLockUnlock(gLock);
		return true;
	}
	IOService *platform = IOService::getPlatform();
	HakiosBluetooth *made = nullptr;
	if (!hakios_bt_register() || platform == nullptr || (made = OSTypeAlloc(HakiosBluetooth)) == nullptr) {
		IOLockUnlock(gLock);
		IOLog("K-btreg cannot create the bluetooth service\n");
		return false;
	}
	if (!made->init() || !made->attach(platform)) {
		made->release();
		IOLockUnlock(gLock);
		IOLog("K-btreg the bluetooth service did not attach\n");
		return false;
	}
	made->setName("bluetooth");
	if (transport_encoding_h4bc) {
		const uint32_t h4bc = 3;     // u32 little-endian, as a device tree property (bluetoothd 0x10015fd98)
		if (OSData *data = OSData::withBytes(&h4bc, sizeof h4bc)) {
			made->setProperty("transport-encoding", data);
			data->release();
		}
	}
	if (!made->start(platform)) {
		made->detach(platform);
		made->release();
		IOLockUnlock(gLock);
		IOLog("K-btreg the bluetooth service did not start\n");
		return false;
	}
	gNode = made;                       // (kept for the boot; never terminated)
	publish_address_locked();           // before registerService, so a matcher sees the address at once
	IOLockUnlock(gLock);
	made->registerService();
	IOLog("K-btreg service \"bluetooth\" registered (transport-encoding %s, address %s)\n",
	    transport_encoding_h4bc ? "3" : "absent", gHaveAddress ? "set" : "not yet");
	return true;
}
