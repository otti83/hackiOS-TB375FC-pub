# usage (Git Bash): runvar.sh <tag> <prev tag>  — copy image, make write/req scripts from the previous tag, write boot_a, request, reboot
set -e
T=$1; P=$2; cd /c/Users/<user>/Desktop/HakiOS; R=scripts/device/run
[ "$1" != "$2" ] || { echo "REFUSED: tag and previous tag are the same (would truncate the scripts)"; exit 1; }
F=stage2b-out/loader-payload-boot_a-full-$T.bin; cp $F artifacts/images/
N=$(sha256sum $F | cut -c1-64); O=$(grep -o '[0-9a-f]\{64\}' $R/write-$P.sh | head -1)
sed -e "s/$O/$N/g" -e "s/$P/$T/g" $R/req$P.sh > $R/req$T.sh 2>/dev/null || sed -e "s/$O/$N/g" -e "s/$P/$T/g" $R/req${P#v}.sh > $R/req$T.sh
sed -e "s/$O/$N/g" -e "s/$P/$T/g" $R/write-$P.sh > $R/write-$T.sh
grep -c $N $R/req$T.sh $R/write-$T.sh
adb push $F //data/local/tmp/cand.bin | tail -1
adb push $R/write-$T.sh $R/req$T.sh //data/local/tmp/ | tail -1
adb shell "/debug_ramdisk/su -c 'sh /data/local/tmp/write-$T.sh && sh /data/local/tmp/req$T.sh'"
adb reboot; date +%T
