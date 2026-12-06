ls -la /root/stage2/ | head -40
ls -la /root/stage2/device-tb375fc-17 | head
grep -n "make-hakios\|gen11\|108-kernel" /root/stage2/*.sh 2>/dev/null | head
ls /root/stage2/logs | tail -15
