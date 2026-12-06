L=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/logs/kernel.log
grep -n 'ndefined symbols' $L | head -3
grep -E '^  "' $L | sed 's/", referenced.*//; s/^  "//' | sort -u > /tmp/u.txt
wc -l < /tmp/u.txt; cat /tmp/u.txt | head -60
