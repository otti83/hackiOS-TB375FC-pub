cd ~/hakios/device-backup/full
ls -la lk_a.bin; sha256sum lk_a.bin | cut -c1-16
strings -n 6 lk_a.bin | grep -i -E "decompress|inflat|gzip|unzip|zimage|lz4|kernel.*(size|large|big|overlap|limit)|(size|large|big).*kernel|ramdisk.*(size|large|overlap)|dtb.*(overlap|size)|overlap|exceed|max_|kernel_addr|load addr|0x4[0-9a-f]{7}|decomp" | head -80
