// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * TB375FC (HakiOS v19) boot-progress glue for the reused legacy display probe (UniXNU-sirius ac0c900
 * package/LegacyDisplayStubs.c, same entry points). This board has no UniXNU boot-progress layer: the HakiOS kernel patch
 * (hakios-ramoops-console.patch) draws its own screen log on the GOP framebuffer. When the display probe takes the
 * framebuffer for the iOS display (boot_progress_prepare_scanout), the HakiOS screen log yields (hakios_screen_yield), so the
 * kernel stops drawing over the frames iOS presents. The ring log (pmsg) is unaffected.
 */
#include <stdbool.h>
#include <stdint.h>

extern void hakios_screen_yield(void);
extern void hakios_bp_stage(const char *s);

/* KeyStoreProbe.cpp (sirius) keeps per-selector counters in these extension rows of the boot-progress page. */
char boot_progress_ext[8][48];

int
boot_progress_pulse_anchor(uintptr_t base, uint64_t bytes, unsigned width, unsigned height, unsigned row_bytes)
{
	(void)base;
	(void)bytes;
	(void)width;
	(void)height;
	(void)row_bytes;
	return 0;
}

int
boot_progress_prepare_scanout(void)
{
	hakios_screen_yield();
	return 1;
}

void
boot_progress_cancel_scanout(void)
{
}

void
boot_progress_stage(const char *text)
{
	hakios_bp_stage(text);
}

/* Weak, as sirius: the UFS direct-scanout helpers of sheng boards; unused here. */
__attribute__((weak)) volatile uint32_t native_ufs_dpu_state;

__attribute__((weak)) uint32_t
native_ufs_dpu_map(unsigned slot, const uint64_t *pages, unsigned count)
{
	(void)slot;
	(void)pages;
	(void)count;
	return 0;
}

/* GopFramebuffer e47c1b8 links the Adreno fence query and the GPU trace ring of the sheng boards (drivers/Adreno740
 * NativeAdrenoPublish.cpp, NativeGpuTrace.h). No GPU driver on this board yet: no fences (the CPU copy path is used) and no
 * trace ring. Same answers as an unselected Adreno740. */
bool
native_adreno_fences_detail(uint32_t *submitted, uint32_t *retired, uint32_t *detail)
{
	(void)submitted;
	(void)retired;
	(void)detail;
	return false;
}

bool
native_adreno_fences(uint32_t *submitted, uint32_t *retired)
{
	return native_adreno_fences_detail(submitted, retired, 0);
}

int
native_gpu_trace_enabled(void)
{
	return 0;
}

void
native_gpu_trace_record(uint32_t event, uint32_t pid, const uint64_t *values, uint32_t count)
{
	(void)event;
	(void)pid;
	(void)values;
	(void)count;
}
