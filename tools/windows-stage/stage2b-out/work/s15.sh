cd /mnt/c/Users/<user>/Desktop/HakiOS/tools-local
for f in expdb-*.bin; do echo "== $f"; strings -n 6 $f | grep -a -E "boot_linux_fdt|kernel_load_addr|zimage|PROFILE\] ::: (load boot|decompress)|mb_kernel|mblock_alloc.*(kernel|dtb)|not taken" | sed -E 's/androidboot\.serialno=[^ ]*/<serial>/g' | cut -c1-220 | sort | uniq -c | head -30; done
