grep -a -E "^   \| " ~/hakios/qemu-uefi-payload/case-good.log | head -20
for c in noinitrd badmagic badcrc; do grep -a -E "^   \| (boot|UEFI)" ~/hakios/qemu-uefi-payload/case-$c.log | head -4; done
