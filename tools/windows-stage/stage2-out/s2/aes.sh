B=/root/stage2/UniXNU/scripts/build-xnu-4k-baseline.sh
sed -n 676,700p $B
grep -n "NATIVE_AES" $B | head -20
sed -n 25,40p /root/stage2/UniXNU/patches/xnu/native-aes-personality.patch
