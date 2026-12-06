# HakiOS v10 after a run (Android root; writes only below /data/local/tmp/ps10-<time>): saves pstore, the boot reason
# and expdb's first 1 MiB, then reports whether THIS run's log came back and how it ended. Only records after this
# run's "HAKIOS-RUN <id>" line are interpreted; anything it cannot attribute is reported as UNKNOWN.
# Usage: sh collect10.sh
O=/data/local/tmp/ps10-$(date +%Y%m%d-%H%M%S)-$$
# a fresh directory only (no -p: an existing one, e.g. a second call in the same second, is refused)
mkdir $O || { echo "FAILED: $O exists or cannot be created"; exit 1; }
echo "saving to $O"
RUN=$(cat /data/local/tmp/last-run-id 2>/dev/null)
echo "$RUN" | grep -q -E '^[0-9a-f]{12}$' || { echo "run id: INVALID or missing ('$RUN'): attribution impossible"; RUN=""; }
getprop ro.boot.bootreason > $O/bootreason.txt
cp /sys/fs/pstore/* $O/ 2>/dev/null
dd if=/dev/block/by-name/expdb of=$O/expdb-0-1M.bin bs=4096 count=256 2>/dev/null
SZ=$(wc -c < $O/expdb-0-1M.bin 2>/dev/null)
[ "$SZ" = 1048576 ] && EXPOK=1 || { EXPOK=0; echo "expdb copy: FAILED (size '$SZ')"; }
NZ=unknown
[ $EXPOK = 1 ] && NZ=$(dd if=$O/expdb-0-1M.bin bs=4096 count=1 2>/dev/null | od -An -tx1 -v | tr -d ' \n0' | wc -c)
# v11: the whole expdb too (AEE records, the ring near 0x7e00000)
dd if=/dev/block/by-name/expdb of=$O/expdb-full.bin bs=1048576 2>/dev/null; echo "expdb full: $(wc -c < $O/expdb-full.bin) B"
chmod 644 $O/* 2>/dev/null
echo "run id: ${RUN:-none}; bootreason: $(cat $O/bootreason.txt); expdb head nonzero hex digits: $NZ"

# this run's records: the lines after the LAST line carrying this run's ID, up to the next other run's ID line
# (the ID field must match exactly: the marker is "HAKIOS-RUN <12 hex> <date> ...", so "<id> " is matched)
seg() { awk -v id="HAKIOS-RUN $RUN " 'index($0, id) { buf = ""; found = 1; on = 1; next } index($0, "HAKIOS-RUN ") { on = 0; next } on { buf = buf $0 ORS } END { if (found) printf "%s", buf; else exit 1 }' "$1"; }
SRC=""
if [ -n "$RUN" ] && [ -s $O/pmsg-ramoops-0 ] && seg $O/pmsg-ramoops-0 > $O/run-records.txt; then
	SRC="pmsg (pstore)"
elif [ -n "$RUN" ] && [ $EXPOK = 1 ]; then
	# after a watchdog return AEE_LK keeps the RAM log 0x48090000.. at expdb+0x4000, so the pmsg zone (0x480f0000,
	# 0x80000 B = hakios-prz-size) is at +0x64000. It is a ring: header u32 sig "DBGC" 0x43474244, start (write
	# cursor), size; data from +12, capacity 0x80000-12. Rebuild it in time order; anything inconsistent = UNKNOWN.
	ZO=$((0x64000)); CAP=$((0x80000 - 12))
	set -- $(od -An -tu4 -j $ZO -N 12 $O/expdb-0-1M.bin)
	XOK=0; WANT=0
	if [ "$1" = 1128743492 ] && [ -n "$3" ] && [ "$2" -lt $CAP ] && [ "$3" -le $CAP ] && [ "$3" -gt 0 ]; then
		ST=$2; SZ2=$3
		if [ $SZ2 -lt $CAP ]; then
			if [ $ST = $SZ2 ]; then
				WANT=$SZ2
				tail -c +$((ZO + 13)) $O/expdb-0-1M.bin | head -c $SZ2 > $O/expdb-pmsg.bin && XOK=1
			fi
		else
			WANT=$CAP
			{ tail -c +$((ZO + 13 + ST)) $O/expdb-0-1M.bin | head -c $((CAP - ST)) && tail -c +$((ZO + 13)) $O/expdb-0-1M.bin | head -c $ST; } > $O/expdb-pmsg.bin && XOK=1
		fi
	fi
	# use it only if THIS call extracted it, with exactly the header's valid byte count, and strings succeeded
	if [ $XOK = 1 ] && [ "$(wc -c < $O/expdb-pmsg.bin)" = "$WANT" ]; then
		if strings -n 4 $O/expdb-pmsg.bin > $O/expdb-pmsg.txt; then   # toybox tr -c mangles ranges; strings checked on the tablet
			seg $O/expdb-pmsg.txt > $O/run-records.txt && SRC="expdb snapshot of the pmsg ring (watchdog / AEE route), in time order"
		else
			echo "expdb pmsg ring: strings failed: UNKNOWN"
		fi
	else
		echo "expdb pmsg ring: no valid header, inconsistent cursor or short extraction (sig/start/size: $*; want $WANT)"
	fi
fi
if [ -z "$SRC" ]; then
	[ -s $O/pmsg-ramoops-0 ] && echo "pmsg: present but this run's ID is NOT in it (older log?)" || echo "pmsg: MISSING"
	echo "END: UNKNOWN (no records attributable to run ${RUN:-none})"
	exit 0
fi
R=$O/run-records.txt
echo "records of run $RUN from: $SRC ($(wc -l < $R) lines)"
echo "last markers:"
grep -a -o -E '\[HAKIOS-(XNU|UEFI)\] [^[]{0,140}' $R | grep -a -E 'K0a|K0b|K-entry|K[0-9]+|STOP|stall|panic|reset|PSCI|TOPRGU|returning' | tail -8
if grep -a -q -E 'PSCI SYSTEM_RESET returned|the PSCI SMC already ran and did not reset' $R; then
	echo "END: the kernel's PSCI reset RETURNED or trapped (logged); what then reset the board is not recorded (TOPRGU backstop expected, unverified)"
elif grep -a -q '\[HAKIOS-XNU\] reset: PSCI SYSTEM_RESET (' $R; then
	echo "END: the kernel reached the PSCI SYSTEM_RESET call (written just before the SMC); no return logged"
else
	echo "END: UNKNOWN (no reset line in this run's records: early-panic reset, watchdog, or a hang)"
fi
