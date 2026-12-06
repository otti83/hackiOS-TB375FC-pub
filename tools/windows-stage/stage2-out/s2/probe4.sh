U=/root/stage2/UniXNU
grep -n "EXTRA\|ARCHIVES" $U/scripts/build-xnu-4k-baseline.sh | grep -v "KERNEL_EXTRA_ARCHIVES=\"\$KERNEL_EXTRA_ARCHIVES -Wl" | head -20
grep -n "def xnu_env" -A40 $U/scripts/unixnu/kernel.py | head -60
