cd /tmp
llvm-objdump -d --no-show-raw-insn --triple=aarch64 --start-address=0x10600 --stop-address=0x11124 lk.elf | sed 's/<_binary[^>]*>//' > blf.dis
grep -c . blf.dis
grep -n -E "#0x3c\]|#0x38\]|#0x3c$|#0x38$" blf.dis
grep -n -E "^ *10600|stp	x29, x30" blf.dis | head -5
