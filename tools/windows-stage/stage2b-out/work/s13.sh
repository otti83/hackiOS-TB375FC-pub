cd /mnt/c/Users/<user>/Desktop/HakiOS/tools-local
for f in expdb-*.bin ~/hakios/device-backup/full/expdb.bin; do echo "== $f"; strings -n 6 $f | grep -a -i -E "decompress|zimage|kernel_load|kernel_addr|mblock|ramdisk_(addr|map|sz)|dtb_addr|booting linux|not taken|kernel.*size" | sed -E 's/[0-9A-Za-z]{12,}//g' | sort | uniq -c | sort -rn | head -40; done
