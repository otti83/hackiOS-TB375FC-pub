O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
W=/mnt/c/Users/<user>/Desktop/HakiOS
mkdir -p /root/stage2/device-tb375fc-17/tests; cp $W/stage2-out/device-tb375fc-17/tests/mt6897_ufs_static_test.py /root/stage2/device-tb375fc-17/tests/
python3 /root/stage2/device-tb375fc-17/tests/mt6897_ufs_static_test.py /root/stage2/device-tb375fc-17/package/Mt6897Ufs $W/third_party/ufs-compare/ShengUfs $O/tree/build/mt6897-ufs $O/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf
