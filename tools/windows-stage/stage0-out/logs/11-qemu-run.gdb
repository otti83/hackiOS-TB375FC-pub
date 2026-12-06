set pagination off
set confirm off
set architecture aarch64
target remote :1234
restore /root/stage0/qemu/inner.bin binary 0x40000000
restore /root/stage0/out/tb375fc.dtb binary 0x47c80000
set $pc = 0x40000000
set $x0 = 0x47c80000
printf "== start: pc=%#lx x0=%#lx\n", $pc, $x0
info registers cpsr
x/6i 0x40000000
hbreak *0x40870000
continue
printf "== reached relocated copy loop: pc=%#lx x1(src)=%#lx\n", $pc, $x1
x/12i 0x40870000
delete
hbreak *0x40000000
continue
printf "== branched to FD_BASE: pc=%#lx x5=%#lx\n", $pc, $x5
dump binary memory /root/stage0/qemu/after-copy.bin 0x40000000 0x40800000
x/8i $pc
delete
stepi 2000
printf "== after 2000 more instructions: pc=%#lx\n", $pc
x/3i $pc
kill
quit
