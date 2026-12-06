cd /root/stage2/xnu-hakios && git log --oneline -3 && git status --short | head
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches
cmp $W/xnu/hakios-ramoops-console.patch /root/stage2/device-tb375fc-17/patches/xnu/hakios-ramoops-console.patch && echo "patch synced"
diff -rq /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17 /root/stage2/device-tb375fc-17 2>&1 | head
