set -e
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
[ -L /userdata ] && rm /userdata            # stray link made by a mis-quoted command earlier
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
mkdir -p /mnt/i/hakios-build/userdata
if [ ! -L $O/userdata ]; then rm -rf $O/userdata; ln -s /mnt/i/hakios-build/userdata $O/userdata; fi
ls -la $O | grep userdata
ls -la / | grep userdata || echo "no stray /userdata"
