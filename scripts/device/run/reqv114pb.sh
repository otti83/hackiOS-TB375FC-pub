# HakiOS v10 run request (Android root, on the tablet). Read-only checks first; refuses unless it is safe to learn
# from the run:
#   - slot a, boot_a = the expected v10 image (EXPECT below),
#   - expdb's first 4 KiB were read in full and are zero (a valid kedump header makes LK restore an OLD pstore
#     snapshot over the ring),
# then saves a unique run ID (checked), writes the run ID line into pmsg (checked) and only then the one-shot UEFI
# request (checked). Usage: sh req10.sh
EXPECT=5f9ca62753c374db3e3cb6f97505e36c21dba69526d2599666d89429b6e0e7dc
IDF=/data/local/tmp/last-run-id
[ "$(getprop ro.boot.slot_suffix)" = "_a" ] || { echo "REFUSED: slot is not a"; exit 1; }
H=$(dd if=/dev/block/by-name/boot_a bs=1048576 2>/dev/null | sha256sum | cut -d' ' -f1)
[ "$H" = "$EXPECT" ] || { echo "REFUSED: boot_a is $H, not the v114pb image"; exit 1; }
HD=$(dd if=/dev/block/by-name/expdb bs=4096 count=1 2>/dev/null | od -An -tx1 -v | tr -d ' \n')
[ ${#HD} = 8192 ] || { echo "REFUSED: could not read expdb's first 4 KiB"; exit 1; }
NZ=$(echo -n "$HD" | tr -d '0' | wc -c)
[ "$NZ" = 0 ] || { echo "REFUSED: expdb's first 4 KiB are not zero (clear the header first, then retry)"; exit 1; }
RUN=$(od -An -tx1 -N6 /dev/urandom | tr -d ' \n')
n=$(od -An -tx1 -N8 /dev/urandom | tr -d ' \n')
echo "$RUN" | grep -q -E '^[0-9a-f]{12}$' && echo "$n" | grep -q -E '^[0-9a-f]{16}$' || { echo "REFUSED: bad random"; exit 1; }
# 1. the run ID is saved and read back before anything reaches pmsg
rm -f $IDF
echo "$RUN" > $IDF && sync && [ "$(cat $IDF 2>/dev/null)" = "$RUN" ] || { echo "REFUSED: could not save the run ID"; exit 1; }
# 2. the run ID line into pmsg; a failed write stops here, with no request
printf "\nHAKIOS-RUN %s %s boot_a=%s\n" "$RUN" "$(date +%FT%T)" "$(echo $H | cut -c1-16)" > /dev/pmsg0 || { echo "REFUSED: pmsg write of the run ID failed (no request made)"; rm -f $IDF; exit 1; }
# 3. the request itself
printf "HAKIOS:BOOT-UEFI:$n" > /dev/pmsg0 || { echo "FAILED: pmsg write of the request failed (no request made; plain reboot = Android)"; rm -f $IDF; exit 1; }
sync
echo "OK run $RUN nonce $n (expdb head zero, boot_a v114pb)"
