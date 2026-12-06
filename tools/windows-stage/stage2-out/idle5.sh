cd /root/stage2
grep -rln "armcpu-self-ipi" --include=*.c --include=*.cpp --include=*.h --include=*.md --include=*.toml . 2>/dev/null | grep -v "/mnt/" | head
