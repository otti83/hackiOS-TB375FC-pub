#!/bin/bash
# v35 SMP variant of 72-qemu-payload.sh (QEMU ONLY, never for the device): also the /cpus reg values of QEMU virt (MPIDR Aff0 1..3
# instead of the MT6897 Aff1 0x100..0x300) and /psci method "hvc" (virt without EL2/EL3: CPU_ON over HVC starts the new core at EL1).
# HakiOS stage 2 v6 (UniXNU-Build): a QEMU-ONLY copy of a payload whose ADT describes QEMU virt instead of MT6897:
# GICv3 distributor 0x08000000 (0x10000), redistributors 0x080a0000 (0xf60000, stride 0x20000), timer 62.5 MHz.
# Everything else (kernel, boot-args, RAM root, trust cache) is the device payload's. NEVER for the device.
#   SRC=<payload.img> DST=<payload-qemu.img> bash 72-qemu-payload.sh
set -euo pipefail
SRC=${SRC:?}; DST=${DST:?}
D=/root/stage2/device-tb375fc-17
Q=/root/stage2/qemu-adt; rm -rf $Q; mkdir -p $Q/soc
export MTOOLS_SKIP_CHECK=1
sed -e 's/reg = <0x0 0x0c400000 0x0 0x40000>,/reg = <0x0 0x08000000 0x0 0x10000>,/' \
    -e 's/<0x0 0x0c440000 0x0 0x200000>;/<0x0 0x080a0000 0x0 0xf60000>;/' \
    -e 's/timebase-frequency = <13000000>;/timebase-frequency = <62500000>;/' \
    -e 's/reg = <0x100>;/reg = <0x1>;/' -e 's/reg = <0x200>;/reg = <0x2>;/' -e 's/reg = <0x300>;/reg = <0x3>;/' \
    -e 's/method = "smc";/method = "hvc";/' \
    -e 's/clock-frequency = <13000000>;/clock-frequency = <62500000>;/' \
    $D/soc/mt6897/dts/mt6897.dtsi > $Q/soc/mt6897.dtsi
grep -n 'reg = <0x[0-9]>;\|method' $Q/soc/mt6897.dtsi
grep -n '0x08000000\|0x080a0000\|62500000' $Q/soc/mt6897.dtsi
dtc -I dts -O dtb -i $Q/soc -o $Q/hw.dtb $D/dts/tb375fc.dts 2>&1 | grep -v Warning || true
cd /root/stage2/UniXNU
./unixnu status --json -D $D 2>/dev/null > $Q/status.json
UCID=$(cat /root/stage2/unique-chip-id.txt)
PYTHONPATH=scripts python3 - $Q $UCID <<'EOF'
import json, sys
from pathlib import Path
from unixnu.devicetree import generate
q, seed = Path(sys.argv[1]), sys.argv[2]
board = json.load(open(q / 'status.json'))['board']
(q / 'kernel.macho.adt').write_bytes(generate(q / 'hw.dtb', board, unique_chip_id=seed, data=True, trust=True))
print('QEMU ADT', (q / 'kernel.macho.adt').stat().st_size, 'bytes')
EOF
cp "$SRC" "$DST"
mdel -i "$DST" ::/EFI/UniXNU/Payloads/kernel.macho.adt
mcopy -i "$DST" $Q/kernel.macho.adt ::/EFI/UniXNU/Payloads/kernel.macho.adt
mdir -i "$DST" ::/EFI/UniXNU/Payloads
sha256sum "$DST"
