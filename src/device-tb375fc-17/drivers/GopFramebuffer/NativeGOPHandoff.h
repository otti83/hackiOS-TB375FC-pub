// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS v40 (make-gopfb-v40.py): the one declaration of the GPU hand-off relay between the display driver (NativeLegacyDisplay.cpp),
// the presenter (NativeGOPPresenter.cpp) and the board's relay (package/LegacyDisplayProbe.cpp). Before, the relay declared and defined
// native_gop_gpu_offer without the format argument the other two pass, so the presenter received whatever was in that register.
#pragma once
#include <stdint.h>
class IOService;
class IOMemoryDescriptor;
// Returns the presenter's sequence number of the accepted offer, 0 if refused.
extern "C" uint64_t native_legacy_gpu_offer(void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);
extern "C" uint64_t native_gop_gpu_offer(IOService *presenter,void *display,IOMemoryDescriptor *memory,uint64_t stride,uint32_t width,uint32_t height,uint32_t format);
// Provided by the display driver: finishes (status 0) or fails the offer with this sequence.
extern "C" void native_legacy_gpu_complete(void *display,int status,uint64_t sequence);
// HakiOS v52 (sheng-fb-flip=1): the board package's OVL flip. prepare returns the byte offset of the second LK buffer (0: no flip), show writes both
// overlays' L0_ADDR to buffer 0 or 1 and returns 0 once both are done with the old buffer, 1 if not within 40 ms. hakios_flip_shown_off: the shown buffer.
extern "C" uint64_t hakios_flip_prepare(uint64_t fbBase,uint64_t fbBytes);
extern "C" int hakios_flip_show(int index);
extern "C" volatile uint64_t native_gop_flip_offset,native_gop_flip_stats[12],hakios_flip_shown_off;
