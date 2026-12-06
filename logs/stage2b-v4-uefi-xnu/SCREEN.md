# First UniXNU XNU boot on TB375FC (2026-11-29 02:32, boot_a = loader-payload-boot_a-full-v4.bin d1710a8f…)

The user took photos of the screen; they are transcribed here.

## Photo 1: UniXNU menu
- `version 0.1.0 | config: \EFI\UniXNU\unixnu.toml`
- Entries:
  1. `UniXNU (TB375FC, RAM root)` (XNU)
  2. Restart
  3. Power off
- `Booting UniXNU (TB375FC, RAM root) in 4 s`
- `drivers 0 loaded / 0 failed   kits 0   acpi 0`

## Photo 2: final screen
- At the top, a green bar and below it a blue bar (full width, boot-progress bars?).
- Text:
```
Unhandled implementation specific error

frames fffffff007413aec fffffff0074116f0 fffffff0074174cc fffffff007416498
pages=0x000000000000bc47
free=0x000000000000ba87
```

The device stayed on this screen. The user then pressed and held the power key. Android booted (bootreason PowerKey; 251 s after the reboot, including the time on the screen).

- pstore held only this boot's console (`boot: Android`), so there is no XNU or UEFI log from DRAM.
- boot_a is unchanged (d1710a8f…), and expdb's head is still zero.
