cd /tmp
python3 - <<'PY'
d=open('/home/<user>/hakios/device-backup/full/lk_a.bin','rb').read()[0x200:0x200+0x102a60]
open('/tmp/lk.bin','wb').write(d)
PY
llvm-objcopy -I binary -O elf64-littleaarch64 --rename-section .data=.text,alloc,load,readonly,code lk.bin lk.elf
llvm-objdump -d --no-show-raw-insn --triple=aarch64 lk.elf | sed 's/<_binary[^>]*>//' > lk.dis
# the arm64 Image magic "ARM\x64" = 0x644d5241: mov #0x5241 + movk #0x644d, lsl #16
grep -n -E "#0x644d, lsl #16|#0x5241" lk.dis | head
for n in $(grep -n "#0x644d, lsl #16" lk.dis | cut -d: -f1); do sed -n "$((n-40)),$((n+25))p" lk.dis; echo =====; done
