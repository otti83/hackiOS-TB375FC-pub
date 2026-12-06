O=/data/local/tmp/bk-gpt; rm -rf $O; mkdir -p $O
D=/dev/block/sdc
N=$(cat /sys/block/sdc/size); NB=$((N/8))           # 4K blocks on LU2
echo "LU2 4K blocks=$NB"
dd if=$D of=$O/gpt-primary.bin bs=4096 count=8 2>/dev/null                 # LBA0..7 (MBR, header, 82*128 entries = 3 blocks)
dd if=$D of=$O/gpt-backup.bin bs=4096 skip=$((NB-8)) count=8 2>/dev/null   # last 8 blocks (backup entries + header)
dd if=/dev/block/sda of=$O/lu0.bin bs=4096 2>/dev/null; dd if=/dev/block/sdb of=$O/lu1.bin bs=4096 2>/dev/null
for p in misc metadata; do dd if=/dev/block/by-name/$p of=$O/$p.img bs=1048576 2>/dev/null; done
cp /data/misc/adb/adb_keys $O/adb_keys 2>/dev/null
tar -czf $O/data-adb.tgz -C /data adb 2>/dev/null
M=$(pm path com.topjohnwu.magisk 2>/dev/null | head -1 | cut -d: -f2); [ -n "$M" ] && cp "$M" $O/magisk.apk
pm list packages 2>/dev/null | grep -i -E "magisk|kernelsu"
settings get global development_settings_enabled; settings get global adb_enabled
chmod 644 $O/*; ls -l $O; sha256sum $O/*
