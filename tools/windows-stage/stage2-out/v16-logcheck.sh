L=${1:-/root/stage2/logs/117-kernel-v16.log}
grep -n -E "build kernel rc|error:|FAILED" $L | tail -20
tail -3 $L
