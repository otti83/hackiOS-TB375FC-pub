#!/bin/bash
# Check that the unique-chip-id seed (never printed) does not appear in the v11 review/log files.
S=$(tr -d '\n\r ' < /root/stage2/unique-chip-id.txt)
[ ${#S} -ge 8 ] || { echo "seed unreadable"; exit 1; }
if grep -rlF -- "$S" /mnt/c/Users/<user>/Desktop/HakiOS/notes/review-v11 /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/logs/v11 /mnt/c/Users/<user>/Desktop/HakiOS/notes/unixnu-analysis/stage2-v11-build.md; then
	echo "SEED FOUND in the files above"
else
	echo "no seed in review/log files (seed length ${#S})"
fi
