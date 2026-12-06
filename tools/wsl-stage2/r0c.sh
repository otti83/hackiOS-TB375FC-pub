mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/UniXNU
./unixnu build userdata -D /root/stage2/device-tb375fc-17 > /root/stage2/logs/120-userdata-hakios.log 2>&1
echo "rc=$?" >> /root/stage2/logs/120-userdata-hakios.log
tail -12 /root/stage2/logs/120-userdata-hakios.log
