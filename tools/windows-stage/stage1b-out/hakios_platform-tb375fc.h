/* Made by tools/boards.py gen from the device packages and soc/ that were there: not kept, not edited. */
/* board tb375fc: Lenovo Xiaoxin Pad Pro 12.7 2025 (TB375FC / TB373FU), 8 GB, mt6897 */
#ifndef HAKIOS_PLATFORM_H
#define HAKIOS_PLATFORM_H

#define HAKIOS_BOARD_NAME               "tb375fc"
#define HAKIOS_BOARD_DESCRIPTION        "Lenovo Xiaoxin Pad Pro 12.7 2025 (TB375FC / TB373FU), 8 GB"
#define HAKIOS_SOC_NAME                 "mt6897"

#define HAKIOS_HAS_GPU_MALI_G52             0
#define HAKIOS_HAS_TOUCH_TD4160             0
#define HAKIOS_HAS_CONNSYS_MT6631           0
#define HAKIOS_HAS_CAMERA_S5KJN1            0

/* [platform] of soc/mt6897.toml */
#define HAKIOS_SOC_IO_BASE                  0x0c000000ULL
#define HAKIOS_SOC_IO_SIZE                  0x14000000ULL
#define HAKIOS_SOC_GIC_DIST                 0x0c400000ULL
#define HAKIOS_SOC_GIC_REDIST               0x0c440000ULL
#define HAKIOS_SOC_UART0                    0x11001000ULL
#define HAKIOS_SOC_CORES                    8u
#define HAKIOS_SOC_CORE_SHIFT               8u
#define HAKIOS_SOC_BIG_CORES                { 4, 5, 6, 7 }
#define HAKIOS_SOC_BIG_CORES_COUNT          4
#define HAKIOS_SOC_PSCI                     "smc"
#define HAKIOS_SOC_GIC_REDIST_SIZE          0x00200000ULL
#define HAKIOS_SOC_UART_CONSOLE             0

/* [blocks] of soc/mt6897.toml */
#define HAKIOS_SOC_TOPCKGEN                 0x10000000ULL
#define HAKIOS_SOC_INFRACFG_AO              0x10001000ULL
#define HAKIOS_SOC_GPIO                     0x10005000ULL
#define HAKIOS_SOC_SPM                      0x1c001000ULL
#define HAKIOS_SOC_TOPRGU                   0x1c00a000ULL
#define HAKIOS_SOC_APMIXED                  0x1000c000ULL
#define HAKIOS_SOC_KEYPAD                   0x1c00e000ULL
#define HAKIOS_SOC_SPI2                     0x11012000ULL
#define HAKIOS_SOC_MSDC1                    0x11240000ULL
#define HAKIOS_SOC_MFGCFG                   0x13fbf000ULL
#define HAKIOS_SOC_MALI                     0x13000000ULL
#define HAKIOS_SOC_MMSYS                    0x14000000ULL
#define HAKIOS_SOC_DISP_MUTEX0              0x14001000ULL
#define HAKIOS_SOC_SMI_COMMON               0x1e801000ULL
#define HAKIOS_SOC_DISP_OVL0                0x14402000ULL
#define HAKIOS_SOC_CONN                     0x18000000ULL
#define HAKIOS_SOC_DISP1_OVL0               0x14602000ULL
#define HAKIOS_SOC_DSI0                     0x1400d000ULL
#define HAKIOS_SOC_DSI1                     0x1420d000ULL
#define HAKIOS_SOC_UFSHCI                   0x112b0000ULL
#define HAKIOS_SOC_GPUEB                    0x13c00000ULL
#define HAKIOS_SOC_SPMI_PMIF                0x1cc04000ULL
#define HAKIOS_SOC_DISP_IOMMU               0x1e802000ULL

/* [loader] of the board file */
#define HAKIOS_LOADER_KERNEL_LOAD           0x40000000ULL
#define HAKIOS_LOADER_CHAIN_STUB            0x4a000000ULL
#define HAKIOS_LOADER_XNU_BASE              0x100000000ULL
#define HAKIOS_LOADER_XNU_SIZE              0xfe000000ULL
#define HAKIOS_LOADER_MARKER                0x4b000000ULL
#define HAKIOS_LOADER_PANIC_LOG             0x4b100000ULL
#define HAKIOS_LOADER_PANIC_LOG_SIZE        0x80000u
#define HAKIOS_LOADER_SCRATCH               0x50000000ULL
#define HAKIOS_LOADER_TEST_BUFFER           0xa0000000ULL
#define HAKIOS_LOADER_CORE_ORDER            { 0, 7, 4, 5, 6, 1, 2, 3 }
#define HAKIOS_LOADER_CORE_ORDER_COUNT      8
#define HAKIOS_LOADER_SYSTEM_PARTITION      "xnusys"

/* [ramoops] of the board file */
#define HAKIOS_RAMOOPS_CONSOLE              0x480af000ULL
#define HAKIOS_RAMOOPS_CONSOLE_SIZE         0x40000u
#define HAKIOS_RAMOOPS_PMSG                 0x480f0000ULL
#define HAKIOS_RAMOOPS_PMSG_SIZE            0x80000u
#define HAKIOS_RAMOOPS_REGION               0x48090000ULL
#define HAKIOS_RAMOOPS_REGION_SIZE          0xe0000u

/* [display] of the board file */
#define HAKIOS_DISPLAY_FB_BASE              0xfc16f000ULL
#define HAKIOS_DISPLAY_FB_SIZE              0x03e90000ULL
#define HAKIOS_DISPLAY_FB_PITCH             11776u
#define HAKIOS_DISPLAY_WIDTH                2944u
#define HAKIOS_DISPLAY_HEIGHT               1840u

/* [fbdiag] of the board file */
#define HAKIOS_FBDIAG_MARKER                0x480ef000ULL
#define HAKIOS_FBDIAG_PROBES                { 0x4a100000ULL, 0x4b200000ULL, 0xa0000000ULL, 0x100000000ULL, 0x1c0000000ULL }

#define HAKIOS_SOC_FIRST_BIG_CORE           4

#endif
