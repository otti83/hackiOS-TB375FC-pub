# usage: runcollect.sh <tag> <prev>  — write+run <tag>, wait for Android, collect into logs/stage2b-<tag>-run1
set -e
T=$1; P=$2; cd /c/Users/<user>/Desktop/HakiOS
bash scripts/device/run/runvar.sh $T $P 2>&1 | tail -2 | tee /dev/stderr | grep -q "^OK run" || { echo "$T: request refused"; exit 1; }
sleep 200; adb wait-for-device
until [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1 ]; do sleep 5; done
D=logs/stage2b-$T-run1; mkdir -p $D
adb shell "/debug_ramdisk/su -c 'sh /data/local/tmp/collect11.sh'" > $D/collect.txt
tail -1 $D/collect.txt
PP=$(grep -o '/data/local/tmp/ps10-[0-9-]*' $D/collect.txt | head -1)
adb shell "/debug_ramdisk/su -c 'cat $PP/run-records.txt'" > $D/run-records.txt
echo "$T collected $(wc -c < $D/run-records.txt) B at $(date +%T)"
