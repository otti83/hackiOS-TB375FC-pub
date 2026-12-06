O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/build/mt6897-ufs
cd $O
llvm-objcopy --remove-section=__DATA,__mod_init_func IOBlockStorageDevice.o t1.o && echo REMOVE-OK
llvm-objcopy --rename-section=__DATA,__mod_init_func=__DATA,__mt_init IOBlockStorageDevice.o t2.o && echo RENAME-OK
llvm-nm IOBlockStorageDevice.o | grep -i "sub_I\|GLOBAL" | head
llvm-objdump --section-headers IOBlockStorageDevice.o | grep -i init
ls /usr/lib/llvm-*/bin/llvm-objcopy 2>/dev/null
