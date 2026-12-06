H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
sed -i 's/\r$//' $H/device-tb375fc-17/tests/ufs_probe_static_test.py
python3 $H/device-tb375fc-17/tests/ufs_probe_static_test.py $H/device-tb375fc-17/patches/xnu/hakios-ramoops-console.patch $H/kernel-v13/mach.development.bcm2837.unstripped.noctf > $H/logs/v13/ufs_probe_static_test.txt 2>&1
echo "rc=$?"; cat $H/logs/v13/ufs_probe_static_test.txt
