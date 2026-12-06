cd /tmp
llvm-objdump -d --no-show-raw-insn --triple=aarch64 --adjust-vma=0x40001000 sec.elf | sed 's/<_binary[^>]*>//' | awk -F: '{a=strtonum("0x"$1)} a>=0x40001050 && a<0x40002000' > se.txt
grep -n "bl	0x40003378" se.txt
for n in $(grep -n "bl	0x40003378" se.txt | cut -d: -f1); do sed -n "$((n-8)),$((n))p" se.txt; echo ---; done
grep -n "sp, #0x20\]" se.txt
