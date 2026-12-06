cd ~/hakios/xnu-kernel-mtk-helio
mkdir -p /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs
bash tests/run.sh > /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt 2>&1; echo rc=$?
grep -n -E "^Ran|^OK|FAIL|uefipl|pmsgreq|tests:" /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs/tests-run.txt | head -20
python3 tests/chainboot_test.py -v 2>&1 | tail -22
