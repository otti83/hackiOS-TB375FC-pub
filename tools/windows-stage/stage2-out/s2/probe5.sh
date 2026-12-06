U=/root/stage2/UniXNU
sed -n 80,92p $U/scripts/build-xnu-4k-baseline.sh
sed -n 214,232p $U/scripts/build-xnu-4k-baseline.sh
grep -rn "XNU_NATIVE_UFS" $U/patches/xnu/*.patch | grep -v "^.*native-aes-personality" | head
grep -rn "LD_KERNEL_ARCHIVES\|XNU_EXTERNAL_KERNEL_ARCHIVES" /root/stage2/xnu-hakios/makedefs/*.def /root/stage2/xnu-hakios/config/Makefile* 2>/dev/null | head -5
