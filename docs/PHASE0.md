# PHASE0 — read-only checks on the device (2026-11-28, after BLU)

Connection: Windows adb 37.0.3 (platform-tools), USB. adb is the `shell` user (no root, user build).
Nothing was written to the device and no settings were changed. The serial number is not recorded.

## 1. getprop

| Property | Value | Meaning |
|---|---|---|
| ro.product.model / device / name | TB373FU | The system is the ROW version (the hardware is the CN TB375FC, DEVICE_BACKUP.md) |
| ro.build.display.id | `TB373FU_ROW_OPEN_USER_M21.814_V_ZUI_17.0.04.021_ST_250420` | As remembered |
| ro.build.version.release / security_patch | 15 / 2025-03-05 | |
| **ro.boot.verifiedbootstate** | **orange** | **BLU done** |
| **ro.boot.flash.locked** | **0** | Unlocked |
| **ro.boot.vbmeta.device_state** | **unlocked** | |
| ro.boot.veritymode | enforcing | vbmeta is stock (verity still enabled). The stock system boots with stock vbmeta + unlocked |
| **ro.boot.slot_suffix** | **_a** | Slot A (B has empty lk/dtbo/spmfw, so we stay on A) |
| ro.boot.hardware | mt8792 | Hardware name of the tablet version (dtbo override) |
| ro.boot.countrycode | CNXX | CN LK |
| ro.virtual_ab.enabled / dynamic_partitions | true / true | |
| ro.debuggable / ro.secure / ro.build.type | 0 / 1 / user | No root |
| uname | `6.1.78-android14-11-gb6577b760481-ab12075023 #1 SMP PREEMPT Thu Jul 11 07:05:47 UTC 2024 aarch64` | Stock GKI |
| MemTotal | 7,858,512 kB | 8 GB device |

## 2. What could and could not be read without root

| Target | Result |
|---|---|
| `/dev/pmsg0` | **Exists** (`c-w--w--w- root log 253,0`) -> there is a path for HakiOS's XNU boot request (written by `tools/boot-xnu.sh`) |
| `/sys/module/ramoops/parameters/` | **Exists** (console_size, ecc, ftrace_size, mem_address, mem_size, pmsg_size, record_size and others). Values give Permission denied |
| `/proc/device-tree/reserved-memory/` | Names are visible. **`mblock-2-pstore` is there** (the only node for the ramoops region) -> **confirmed on the device that LK injects ramoops at run time**. Also `mblock-14-framebuffer`, `mblock-16-gz`, `mblock-4-BL31-reserved` and others, the same list as the LK log (expdb) |
| `/proc/device-tree/chosen/` | `atag,videolfb`, `atag,videolfb-fb_base_h/_l`, `atag,videolfb-vramSize`, `ram_console`, `log_store`, `bootargs` and others exist. Values give Permission denied |
| `/proc/device-tree/hypervisor/` | Exists (compatible, status). Values give Permission denied |
| `/sys/fs/pstore`, `/proc/cmdline`, `/proc/iomem`, `/sys/firmware/fdt` | Permission denied |

-> The remaining values (the record/ftrace sizes of ramoops and the exact location of the console, Kernel code in `/proc/iomem`, the final FDT from LK, the hypervisor status) need **root (patch init_boot with Magisk)**.

## 3. Next checks

1. `fastboot getvar all` (needs `adb reboot bootloader`, i.e. involves a reboot): unlocked, current-slot, partition-size, secure and so on.
2. After getting root: dump `/sys/module/ramoops/parameters/*`, `/sys/fs/pstore/`, `/sys/firmware/fdt`, and `/proc/iomem`.
3. Whether `fastboot boot` (booting the stock boot_a from RAM) is possible.

## 4. fastboot (2026-11-28)

Windows has no driver for the MediaTek fastboot (USB `0e8d:201c`, class FF/42/03) (Code 28). Google's signed driver has a non-matching ID, and manual assignment in Device Manager also failed.
-> **Use usbipd-win 5.3.0 to pass the USB to WSL and use the Linux fastboot** (run `usbipd bind --hardware-id 0e8d:201c` once as administrator, then `usbipd attach --wsl --busid 1-1` each time). adb stays on Windows. The transfer rate is about 0.3 MB/s (26 seconds for 8 MB).

`fastboot getvar all` (`devices/tb375fc/phase0/fastboot-getvar-all.txt`, SN removed):
`unlocked: yes`, `secure: no`, `current-slot: a`, `slot-successful:a: yes`, `slot-retry-count:a: 1`,
**`slot-unbootable:b: no` / `slot-retry-count:b: 7` (B is empty yet treated as bootable. If A becomes unbootable, it may fall to B and stop at preloader/BROM)**,
`modelname: TB375FC`, `hwboardid: MT8792_8+128_27`, `version-bootloader: P98300DA2_e4a477455_202504301844`, `max-download-size: 0x8000000`,
partition-size: boot_a 0x4000000, init_boot_a 0x800000, vendor_boot_a 0x4000000, lk_a 0x1000000, dtbo_a 0x800000, super 0x240000000.
`fastboot boot` is not supported (user confirmed: unknown command).

## 5. root (Magisk v31.1)

- Ran `boot_patch.sh` from the official APK (SHA-256 `89cefac0…c6e7`) via adb shell and patched the backed-up `init_boot_a.bin` on the device ("Stock boot image detected", ramdisk is lz4_legacy, KEEPVERITY/KEEPFORCEENCRYPT=true).
- `fastboot flash init_boot_a` (patched version SHA-256 `08989df7…8da4`, WSL `~/hakios/device-images/`) -> **Android booted normally (orange)**.
  -> **This LK, in the orange state, accepts a modified init_boot with the stock vbmeta unchanged**. The approach of putting the loader in boot_a is expected to pass under the same condition.
- How to revert: `fastboot flash init_boot_a <backup init_boot_a.bin>`.
- su from the shell needed permission in Magisk's "Superuser" (at first `su: request rejected (2000)`). The su path is `/debug_ramdisk/su`.

## 6. Values read with root

| Item | Value |
|---|---|
| ramoops | mem_address 0x48090000, mem_size 0xe0000, record_size 0x1000, console_size 0x40000, **ftrace_size 0x1000**, pmsg_size 0x80000, **ecc 0**, max_reason 2 |
| -> console / ftrace / pmsg | **0x480AF000** / 0x480EF000 / **0x480F0000** (matches the values in board.toml) |
| /sys/fs/pstore | Empty (no log from the previous boot) |
| /proc/iomem | Kernel code 0x40010000–0x41b7ffff, Kernel data 0x41f90000–0x4222ffff, GICD 0x0c400000–0x0c43ffff, **GICR 0x0c440000–0x0c63ffff** (0x200000), serial 0x11001000/2000/3000/4000 |
| cmdline (excerpt) | `ramoops.mem_address=0x48090000 ramoops.mem_size=0xe0000 ramoops.pmsg_size=0x80000 ramoops.console_size=0x40000`, `kvm-arm.mode=protected`, **`mtk_printk_ctrl.disable_uart=1`**, `console=tty0`, `8250.nr_uarts=4`, `arm64.nomte`, `allow_mismatched_32bit_el0` |
| Final FDT from LK | `/chosen/atag,videolfb-fb_base_l = 0xfc16f000`, `vramSize = 0x3e90000`, LCM name `nt36532_dsi_vdo_144hz_boe_lcm_drv`, `reserved-memory/mblock-2-pstore` ("mediatek,pstore", 0x48090000+0xe0000), `mblock-14-framebuffer`, `hypervisor` ("mediatek,geniezone-hyp", status disabled). The FDT itself contains the SN, so it is saved only in WSL `~/hakios/device-images/live-fdt.dtb` |
| Entry EL | **EL1** (the `kvm` module exists but there is no `/dev/kvm` = not entered at EL2. The `gz_*` modules are loaded = GenieZone is at EL2) |
| CPU | `CPU part 0xd46` (Cortex-A510) ×4, `0xd4d` (Cortex-A715) ×4 |
