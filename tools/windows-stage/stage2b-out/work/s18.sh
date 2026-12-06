cd /tmp
llvm-objcopy -I binary -O elf64-littleaarch64 --rename-section .data=.text,alloc,load,readonly,code lk.bin lk.elf
llvm-objdump -d --triple=aarch64 --start-address=0x10b60 --stop-address=0x10ee0 lk.elf | sed 's/^ *//' > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/work/lk/blf.txt
llvm-objdump -d --triple=aarch64 --start-address=0xf100 --stop-address=0xf480 lk.elf | sed 's/^ *//' > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/work/lk/dk.txt
wc -l /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/work/lk/*.txt
