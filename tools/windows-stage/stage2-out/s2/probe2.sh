O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
grep -rn "armcpu_spi_attach\|armcpu_spi_mask" $O/tree/drivers/ArmCpu | head -5
ls $O/tree/build/storage-abi $O/tree/build/storage-abi/include 2>/dev/null | head
ls $O/tree/refer/IOStorageFamily | head; git -C $O/tree/refer/IOStorageFamily log --oneline -1 2>/dev/null
NM=$(ls $O/toolchain/llvm/bin/llvm-nm 2>/dev/null || which llvm-nm)
echo NM=$NM; $NM $O/kernel/kernel.macho 2>/dev/null | grep -c . ; $NM $O/kernel/kernel.macho 2>/dev/null | grep -i "armcpu_spi\|__ZTV20IOBlockStorageDevice\|IOBlockStorageDevice10gMetaClass" | head
ls $O/tree/scripts | grep -E "prepare-storage|build-sheng-source|kernel_target"
