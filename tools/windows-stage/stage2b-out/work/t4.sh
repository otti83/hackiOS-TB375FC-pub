cd ~/hakios/xnu-kernel-mtk-helio
sed -i 's/\r$//' loader/uefipl.h loader/mtkloader.c loader/start.S loader/chainboot.py tests/uefipl_test.c tests/chainboot_test.py
HAKIOS_BOARD=tb375fc bash loader/build.sh 2>&1 | grep -E "error|build.sh: tb" 
cc -std=gnu11 -Wall -Wextra -Werror -O2 -Iloader tests/uefipl_test.c -o /tmp/uefipl_test && /tmp/uefipl_test
python3 tests/chainboot_test.py 2>&1 | tail -3
bash tests/run.sh > /tmp/run.txt 2>&1; echo run rc=$?; tail -1 /tmp/run.txt
