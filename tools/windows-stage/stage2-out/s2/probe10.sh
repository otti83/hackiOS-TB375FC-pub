O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
ls $O/toolchain/llvm/bin 2>/dev/null | grep -i objcopy; $O/toolchain/llvm/bin/llvm-objcopy --version 2>/dev/null | head -2; llvm-objcopy --version | head -2
grep -n "objcopy\|mod_init\|globalize\|__GLOBAL__sub_I\|late" /root/stage2/UniXNU/scripts/build-sheng-source-storage.py | head -20
