cd /tmp
F=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd
dd if=$F of=sec.bin bs=4096 skip=1 count=9 status=none
llvm-objcopy -I binary -O elf64-littleaarch64 --rename-section .data=.text,alloc,load,readonly,code sec.bin sec.elf
llvm-objdump -d --no-show-raw-insn --triple=aarch64 --adjust-vma=0x40001000 sec.elf | sed 's/<_binary[^>]*>//' | awk -F: '{a=strtonum("0x"$1)} a>=0x40001050 && a<0x40002000' > se.txt
grep -n -E "	(adrp|add|mov|ldr|ldp)	x23\b|, x23\]|x23, " se.txt | head -20
