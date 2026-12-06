cd ~/hakios/xnu-kernel-mtk-helio
cat stage1d-out 2>/dev/null; cat /mnt/c/Users/<user>/Desktop/HakiOS/stage1d-out/hakios_platform-tb375fc.h | grep -v "^$" | head -80
grep -n "define KERNEL_PA\|define CHAIN_STUB_PA\|define MARKER_PA\|define PANIC_LOG_BASE\|^static void out(\|^static void out_hex\|^static void out_dec\|^static void dbg_puts\|cntpct\|static uint64_t ticks\|dbg_delay_ms(uint\|struct payload_header {\|define PAYLOAD_MAGIC\|^#include\|psci_system_reset\|static void chain_android" loader/mtkloader.c | head -60
