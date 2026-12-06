// HakiOS a80211 (draft, not built): the registry entries by which iPadOS 17.7.11 finds the Wi-Fi interface,
// and IONetworkStack for configd's interface namer. Compiled LATE (build-tb375fc-legacy-display.py compile_object(...,
// late=True)): its metaclasses are registered by hakios_wlan_register() between OSMetaClass::preModLoad and postModLoad,
// as Tb375fcBattery.cpp / Tb375fcBacklight.cpp do (the early registration of package classes left them unregistered, v18).
//
// Sources, merged (a80211-port.md section 3.4):
//   - oosexgang/xnu-kernel-mtk-helio fa0e15f kernel/overlay/iokit/Kernel/HakiosWLAN.cpp (MIT, per NOTICE): the two-level
//     IO80211Controller <- IONetworkInterface shape, the properties, no user client (=> "Falling back to IOCTL path");
//   - the same tree's iokit/Kernel/MiniIONetworkStack.cpp (MIT): IONetworkStack + a user client that can be opened;
//   - UniXNU-sheng 9a69dc2 package/WifiNet.cpp (BSD-2-Clause-Patent) publish_registry() and WifiProbe.cpp publishMac():
//     the interface class named IO80211Interface (a subclass of IONetworkInterface, as UniXNU evb10 registers on 21H461),
//     /chosen mac-address-wifi0 and /arm-io/wlan local-mac-address in the device-tree plane.
// Why each entry (notes/wireless/apple80211-17-abi.md sections 2, 4, 5; UniXNU evb10 / sheng device records):
//   - wifid: IOServiceAddMatchingNotification({IOPropertyMatch: {IO80211InterfaceRole: "Infrastructure"}}), BSD name from
//     IOInterfaceName; IO80211.framework binds through IOInterfaceName, IOServiceOpen fails -> IOCTL path.
//   - SystemConfiguration: lists IONetworkInterface objects; Wi-Fi when the parent IOObjectConformsTo("IO80211Controller");
//     the hardware address from the parent's IOMACAddress.
//   - configd's InterfaceNamer: waits for IONetworkStack, opens it, then publishes "IOKit quiet".
//   - MobileGestalt (vmm-present = 1 on this board): wifi capability / WifiAddressData from /chosen mac-address-wifi0;
//     wifid aborts a join without it (UniXNU sheng WifiProbe.cpp comment). MG caches the answer on the Data volume.
// The kernel.macho of 21H461 has no IONetworkingFamily / IO80211Family classes (ABI note section 5), so the names are free.
// The MAC address is never logged.
#include <IOKit/IOLib.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <IOKit/IOKitKeys.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IORegistryEntry.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSNumber.h>
#include <mach/kmod.h>
#include <sys/proc.h>
#include "hakios_wlan.h"

extern "C" kmod_info_t g_kernel_kmod_info;
extern "C" void hakios_wlan_static_init(void) __asm__("__GLOBAL__sub_I_HakiosWLAN.cpp");

class IO80211Controller : public IOService
{
	OSDeclareDefaultStructors(IO80211Controller);
};
OSDefineMetaClassAndStructors(IO80211Controller, IOService);

class IONetworkInterface : public IOService
{
	OSDeclareDefaultStructors(IONetworkInterface);
};
OSDefineMetaClassAndStructors(IONetworkInterface, IOService);

// The interface: an IONetworkInterface with wifid's properties. No user client, on purpose (see the top).
class IO80211Interface : public IONetworkInterface
{
	OSDeclareDefaultStructors(IO80211Interface);

public:
	IOReturn newUserClient(task_t owningTask, void *securityID, UInt32 type, OSDictionary *properties,
	    IOUserClient **handler) APPLE_KEXT_OVERRIDE
	{
		static unsigned said;

		if (said++ < 8) {
			IOLog("K-wl registry: a user client of type %u is asked for: there is none (IOCTL path)\n", (unsigned)type);
		}
		return kIOReturnUnsupported;
	}
};
OSDefineMetaClassAndStructors(IO80211Interface, IONetworkInterface);

// What configd's interface namer opens. Interfaces here are born with their names, so a naming command is only noted.
class IONetworkStackUserClient : public IOUserClient
{
	OSDeclareDefaultStructors(IONetworkStackUserClient);

public:
	bool start(IOService *provider) APPLE_KEXT_OVERRIDE
	{
		char who[32] = "?";

		if (!IOUserClient::start(provider)) {
			return false;
		}
		proc_selfname(who, sizeof(who));
		IOLog("K-wl registry: IONetworkStack opened by %s; registry busy state %u\n", who,
		    (unsigned)IOService::getServiceRoot()->getBusyState());
		return true;
	}
	IOReturn clientClose(void) APPLE_KEXT_OVERRIDE
	{
		if (!isInactive()) {
			terminate();
		}
		return kIOReturnSuccess;
	}
	IOReturn setProperties(OSObject *properties) APPLE_KEXT_OVERRIDE
	{
		static unsigned said;

		if (said++ < 4) {
			IOLog("K-wl registry: IONetworkStack asked to name an interface: en0 is named already\n");
		}
		return kIOReturnSuccess;        // (UniXNU sheng answers success; hakios 16.5 answered unsupported. Either ends the namer's wait.)
	}
};
OSDefineMetaClassAndStructors(IONetworkStackUserClient, IOUserClient);

class IONetworkStack : public IOService
{
	OSDeclareDefaultStructors(IONetworkStack);

public:
	bool start(IOService *provider) APPLE_KEXT_OVERRIDE
	{
		if (!IOService::start(provider)) {
			return false;
		}
		setProperty(kIOUserClientClassKey, "IONetworkStackUserClient");
		return true;
	}
};
OSDefineMetaClassAndStructors(IONetworkStack, IOService);

namespace {

int gRegistered;   // 0 not yet, 1 registered, -1 failed (then nothing of this file is used)

bool hakios_wlan_register()
{
	if (gRegistered) {
		return gRegistered > 0;
	}
	void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
	if (!handle) {
		gRegistered = -1;
		IOLog("K-wl registry: preModLoad failed: no Wi-Fi registry entries\n");
		return false;
	}
	hakios_wlan_static_init();
	gRegistered = OSMetaClass::postModLoad(handle) ? -1 : 1;
	IOLog("K-wl registry: classes %s\n", gRegistered > 0 ? "registered" : "NOT registered (postModLoad)");
	return gRegistered > 0;
}

// attach, start, register: the service, or nullptr
IOService *publish(IOService *service, IOService *provider, const char *name)
{
	if (service == nullptr || !service->attach(provider)) {
		OSSafeReleaseNULL(service);
		return nullptr;
	}
	service->setName(name);
	if (!service->start(provider)) {
		service->detach(provider);
		service->release();
		return nullptr;
	}
	service->registerService();
	return service;
}

}  // namespace

// The system's own record of the Wi-Fi address, as a boot loader leaves it in the device tree (no class needed).
extern "C" void HakiosWLANPublishMac(const uint8_t *address)
{
	unsigned done = 0;

	if (IORegistryEntry *chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane)) {
		if (!chosen->getProperty("mac-address-wifi0")) {
			chosen->setProperty("mac-address-wifi0", (void *)address, 6);
			done |= 1;
		}
		chosen->release();
	}
	// (the node exists only when dts/tb375fc.dts exports wlan: a80211-port.md section 4.2)
	if (IORegistryEntry *wlan = IORegistryEntry::fromPath("/arm-io/wlan", gIODTPlane)) {
		if (!wlan->getProperty("local-mac-address")) {
			wlan->setProperty("local-mac-address", (void *)address, 6);
			done |= 2;
		}
		wlan->release();
	} else {
		IOLog("K-wl registry: no /arm-io/wlan in the device tree: launchd will not start wifid (_LimitLoadToDeviceTree)\n");
	}
	IOLog("K-wl registry: Wi-Fi address published:%s%s\n", done & 1 ? " /chosen" : "", done & 2 ? " /arm-io/wlan" : "");
}

// Once, when en0 exists (HakiosNet.c).
extern "C" void HakiosWLANStart(const char *interface, const uint8_t *address)
{
	if (!hakios_wlan_register()) {
		return;
	}
	IOService *platform = IOService::getPlatform();
	IOService *resources = IOService::getResourceService();

	// IONetworkStack where the real one is (IOService:/IOResources/IONetworkStack); UniXNU sheng puts it under the platform.
	if (IONetworkStack *stack = OSTypeAlloc(IONetworkStack)) {
		if (!resources || !stack->init() || !publish(stack, resources, "IONetworkStack")) {
			IOLog("K-wl registry: IONetworkStack did not start\n");
		} else {
			stack->release();
		}
	}

	IO80211Controller *controller = OSTypeAlloc(IO80211Controller);
	IO80211Interface *wlan = OSTypeAlloc(IO80211Interface);
	if (platform == nullptr || controller == nullptr || wlan == nullptr || !controller->init() || !wlan->init()) {
		OSSafeReleaseNULL(controller);
		OSSafeReleaseNULL(wlan);
		IOLog("K-wl registry: cannot create the services\n");
		return;
	}
	if (OSData *mac = OSData::withBytes(address, 6)) {
		controller->setProperty("IOMACAddress", mac);
		mac->release();
	}
	controller->setProperty("IOBuiltin", true);
	controller = static_cast<IO80211Controller *>(publish(controller, platform, "HakiosWLANController"));
	if (controller == nullptr) {
		wlan->release();
		IOLog("K-wl registry: the controller did not start\n");
		return;
	}
	wlan->setProperty("IOInterfaceName", interface);
	wlan->setProperty("BSD Name", interface);
	wlan->setProperty("IOInterfaceNamePrefix", "en");
	if (OSNumber *number = OSNumber::withNumber(6ULL, 32)) {        // IFT_ETHER
		wlan->setProperty("IOInterfaceType", number);
		number->release();
	}
	if (OSNumber *number = OSNumber::withNumber(static_cast<unsigned long long>(interface[2] - '0'), 32)) {
		wlan->setProperty("IOInterfaceUnit", number);
		number->release();
	}
	wlan->setProperty("IOBuiltin", true);
	wlan->setProperty("IOPrimaryInterface", true);
	wlan->setProperty("IO80211InterfaceRole", "Infrastructure");
	if (publish(wlan, controller, "HakiosWLAN") == nullptr) {
		IOLog("K-wl registry: the interface service did not start\n");
	} else {
		wlan->release();
		IOLog("K-wl registry: IO80211Controller / IO80211Interface (%s, Infrastructure) published\n", interface);
	}
	controller->release();
}
