cd /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
{ bash work/g3.sh; echo; EXTRA=-fno-inline bash work/g3.sh; } > logs/android-path-unchanged-v4.txt 2>&1
grep -E "loader_fault|DIFF|identical" logs/android-path-unchanged-v4.txt
