cd /tmp; sed -n '120,135p;500,548p' secentry.txt; grep -n "sub	sp\|add	sp" secentry.txt | head
llvm-objdump -d --no-show-raw-insn --triple=aarch64 --adjust-vma=0x40001000 sec.elf | sed 's/<_binary[^>]*>//' | awk -F: '{a=strtonum("0x"$1)} a>=0x40003378 && a<=0x40003410'
