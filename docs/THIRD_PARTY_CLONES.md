# third_party clones (not included; clone again from these)

- `third_party/boot/TB375FC-LK-patch`: https://github.com/ifg/TB375FC-LK-patch @ 841c9ba
- `third_party/gpu-compare/Mali`: https://github.com/Ken-u/Mali.git @ 7167b67
- `third_party/gpu-compare/MaliMetal`: https://github.com/Ken-u/MaliMetal.git @ ed4d549
- `third_party/gpu-compare/UniXNU-evb10`: https://github.com/Ken-u/UniXNU-evb10.git @ 8ae5c74
- `third_party/gpu-compare/UniXNU-rk3588-common`: https://github.com/Ken-u/UniXNU-rk3588-common.git @ 10df4ce
- `third_party/hakios/Hackios-mt6833-port`: https://github.com/AnkitChoudhary-1/Hackios-mt6833-port @ c24467f
- `third_party/hakios/hakios-uefi`: https://github.com/oosexgang/hakios-uefi @ 93e98ee
- `third_party/hakios/hakios-xnu-kernel`: https://github.com/oosexgang/hakios-xnu-kernel @ 62e09f85
- `third_party/hakios/xnu-kernel-mtk-helio`: https://github.com/oosexgang/xnu-kernel-mtk-helio @ fa0e15f
- `third_party/lenovo/android_device_lenovo_TB373FU`: https://github.com/LosSantosPro/android_device_lenovo_TB373FU @ 92c6b85
- `third_party/lenovo/android_device_lenovo_TB375FC`: https://github.com/LosSantosPro/android_device_lenovo_TB375FC @ 5a808ef
- `third_party/lenovo/tb375fc-pixelos-port`: https://github.com/Villode/tb375fc-pixelos-port @ 73aa4b2
- `third_party/lenovo/TB375FC_OrangeFox_device_tree`: https://github.com/Villode/TB375FC_OrangeFox_device_tree @ 1dc280a
- `third_party/mt6897/LosSantosPro_android_device_lenovo_TB375FC-kernel`: https://github.com/LosSantosPro/android_device_lenovo_TB375FC-kernel @ 4c70909
- `third_party/mt6897/LosSantosPro_android_kernel_6.1`: https://github.com/LosSantosPro/android_kernel_6.1 @ 2cb2e67
- `third_party/mt6897/LosSantosPro_android_vendor_lenovo_TB375FC`: https://github.com/LosSantosPro/android_vendor_lenovo_TB375FC @ f057b45
- `third_party/mt6897/mt6897-devs_android_kernel_6.1`: https://github.com/mt6897-devs/android_kernel_6.1 @ 606f36c
- `third_party/mt6897/mt6897-devs_android_kernel_device_modules_6.1`: https://github.com/mt6897-devs/android_kernel_device_modules_6.1 @ 12b6f0b
- `third_party/mt6897/Xeno761_Aphelion-Kernel`: https://github.com/Xeno761/Aphelion-Kernel @ d3a2216
- `third_party/ufs-compare/Hackios-mt6833-port`: https://github.com/AnkitChoudhary-1/Hackios-mt6833-port.git @ c24467f
- `third_party/ufs-compare/mtk-vendor`: https://github.com/mt6897-devs/android_kernel_device_modules_6.1 @ 12b6f0b
- `third_party/ufs-compare/ShengUfs`: https://github.com/UniXNU/ShengUfs.git @ 02a67a7
- `third_party/ufs-compare/tb375fc-linux`: https://github.com/u0n0u/tb375fc-linux @ a887fcc34
- `third_party/ufs-compare/UniXNU-tb375fc`: https://github.com/billyham07/UniXNU-tb375fc.git @ cc4da0e
- `third_party/ui-compare/ShengHidInput`: https://github.com/UniXNU/ShengHidInput.git @ 71a40e7
- `third_party/ui-compare/ShengNovatekTouch`: https://github.com/UniXNU/ShengNovatekTouch.git @ 3b44b1b
- `third_party/ui-compare/UniXNU-qemu`: https://github.com/xVanTuring/UniXNU-qemu.git @ 97b75b1
- `third_party/ui-compare/UniXNU-sheng`: https://github.com/UniXNU/UniXNU-sheng.git @ 9a69dc2
- `third_party/ui-compare/UniXNU-sirius`: https://github.com/HuajiFruit/UniXNU-sirius.git @ ac0c900

Wireless reuse sources (WSL /root/stage2/wireless):
- 0xBEEBAD_hakios-mt6768: https://github.com/0xBEEBAD/hakios-mt6768
- Arxusion_AirportMtkWlan: https://github.com/Arxusion/AirportMtkWlan
- Ath12kWifi: https://github.com/UniXNU/Ath12kWifi
- QcaBluetooth: https://github.com/UniXNU/QcaBluetooth
- buntos-TB375FC: https://github.com/blackmallangcow/buntos-TB375FC
- hakios-mtk-branch-a962798: (no git)
- laobamac_SimpleMtkWlan: https://github.com/laobamac/SimpleMtkWlan
- oosexgang_hakios-xnu-kernel: https://github.com/oosexgang/hakios-xnu-kernel
- oosexgang_xnu-kernel-mtk-helio: https://github.com/oosexgang/xnu-kernel-mtk-helio

## Third-party material that is included in this repository

- `third_party/reference/oosexgang-hakios-xnu-kernel-mtk-docs/`: Wi-Fi / Bluetooth / Helio porting documents of the HakiOS MT6768 port,
  copied from github.com/oosexgang/hakios-xnu-kernel (branch `mtk`, commit a962798). Not our work; see its `SOURCE.md`.
- `src/UniXNU-hakios/patches/`: our commits on UniXNU exported as patches, on top of the upstream base in `BASE.txt`. Some patches carry
  upstream commits and keep their original authors (names and e-mail addresses in the `From:` headers) and their original text.
- `src/gpu/`: mesa (PanVK) patches and metal2vulkan diffs keep the upstream authors in their headers; `MaliMetal-local/` is based on
  Ken-u/MaliMetal (its own notes, partly in Chinese, are unchanged).
- `third_party/mt6897/`: Lenovo's device tree, decoded, for analysis only.
