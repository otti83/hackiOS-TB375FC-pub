#!/bin/bash
# Read selected, non-identifying properties from the live FDT (no serial numbers printed).
F=/root/stage0/inputs/private/live-fdt.dtb
dtc -I dtb -O dts -o /root/stage0/inputs/private/live-fdt.dts "$F" 2>/dev/null
D=/root/stage0/inputs/private/live-fdt.dts
g() { printf '%-55s ' "$1 $2:"; fdtget -t "$3" "$F" "$1" "$2" 2>&1 | head -c 300; echo; }
echo "model: $(fdtget "$F" / model)"; echo "compatible: $(fdtget "$F" / compatible)"
g / '#address-cells' x; g / '#size-cells' x
for n in $(fdtget -l "$F" /cpus); do
  case $n in cpu@*) printf '%s reg=%s compat=%s method=%s\n' "$n" "$(fdtget -t x "$F" /cpus/$n reg)" "$(fdtget "$F" /cpus/$n compatible)" "$(fdtget "$F" /cpus/$n enable-method)";; esac
done
g /cpus '#address-cells' x
echo "--- interrupt controller nodes"; grep -n 'gic-v3' "$D" | head
IC=$(grep -B3 '"arm,gic-v3"' "$D" | grep -o '[a-z-]*interrupt-controller@[0-9a-f]*\|interrupt-controller@[0-9a-f]*' | head -1); echo "IC=$IC"
P=$(fdtget -l "$F" / | grep -m1 '^interrupt-controller'); echo "root IC: $P"
[ -n "$P" ] && { g /$P reg x; g /$P '#interrupt-cells' x; g /$P compatible s; }
T=$(fdtget -l "$F" / | grep -m1 '^timer'); echo "timer node: $T"; [ -n "$T" ] && { g /$T interrupts x; g /$T clock-frequency x; g /$T compatible s; }
PS=$(fdtget -l "$F" / | grep -m1 '^psci'); echo "psci node: $PS"; [ -n "$PS" ] && { g /$PS compatible s; g /$PS method s; }
for m in $(fdtget -l "$F" / | grep '^memory'); do g /$m reg x; g /$m device_type s; done
for p in linux,initrd-start linux,initrd-end atag,videolfb-fb_base_l atag,videolfb-fb_base_h atag,videolfb-vramSize atag,videolfb-lcmname; do g /chosen $p x; done
printf 'lcmname: '; fdtget "$F" /chosen atag,videolfb-lcmname 2>/dev/null || grep -o 'nt36532[a-z0-9_]*' "$D" | head -1
echo "--- framebuffer reserved-memory"; grep -n -A3 'framebuffer' "$D" | grep -v -i serial | head -20
echo "--- watchdog/keypad"; grep -n 'watchdog@\|kp@\|toprgu' "$D" | head
