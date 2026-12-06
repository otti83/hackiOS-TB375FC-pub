// SPDX-License-Identifier: BSD-2-Clause-Patent
// The identity that keys AppleKeyStoreState's software wrapping (drivers/AppleKeyStoreState NativeKeyStoreEvents.cpp:28).
// Copied unchanged from UniXNU-sheng 9a69dc2 package/KeyStoreProbe.cpp:67-80 (the reused sirius ac0c900 KeyStoreProbe.cpp
// predates this hook). /chosen/unique-chip-id is the platform seed DarwinBoot writes from --unique-chip-id (never stored in a
// repository). Zero when the platform has none, which fails wrapping.
#include <IOKit/IORegistryEntry.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <libkern/c++/OSData.h>

extern "C" size_t native_aks_device_id(uint8_t *out, size_t capacity);

size_t native_aks_device_id(uint8_t *out, size_t capacity) {
    IORegistryEntry *chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane);
    OSData *id = chosen ? OSDynamicCast(OSData, chosen->getProperty("unique-chip-id")) : nullptr;
    size_t n = 0;
    if (id && id->getLength() >= 8 && id->getLength() <= capacity) {
        const uint8_t *bytes = static_cast<const uint8_t *>(id->getBytesNoCopy());
        bool nonzero = false;
        for (unsigned i = 0; i < id->getLength(); ++i) { out[i] = bytes[i]; nonzero |= bytes[i] != 0; }
        if (nonzero) n = id->getLength();
    }
    if (chosen) chosen->release();
    return n;
}
