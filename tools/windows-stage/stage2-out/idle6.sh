cd /root/stage2/UniXNU
F=drivers/ArmCpu/ArmCpu.cpp
wc -l $F
grep -n "self-ipi\|selfIpi\|self_ipi\|spi-ipi\|SGI\|sgi\|wfi\|idle\|cpus\b" $F | head -60
echo ==== docs
grep -n -i -B2 -A4 "self-ipi" docs/devices/orangepi5.md docs/devices/sirius.md | head -60
