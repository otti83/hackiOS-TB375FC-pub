cd /tmp
F=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd
dd if=$F of=sec.bin bs=4096 skip=1 count=9 status=none
llvm-objcopy -I binary -O elf64-littleaarch64 --rename-section .data=.text,alloc,load,readonly,code sec.bin sec.elf
llvm-objdump -d --no-show-raw-insn --triple=aarch64 --adjust-vma=0x40001000 sec.elf | sed 's/<_binary[^>]*>//' | awk -F: '{a=strtonum("0x"$1)} a>=0x40001000 && a<=0x400018a0' > secentry.txt
grep -n -E "sp, #0x20\]|sp, #0x20$|add\s+x[0-9]+, sp, #0x20" secentry.txt
grep -n -B12 "40001894:" secentry.txt | grep -E "x0|x1,|x2|x1 |w2" | tail -12
grep -c . secentry.txt
