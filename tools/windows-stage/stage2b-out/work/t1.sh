cd ~/hakios/xnu-kernel-mtk-helio
sed -i 's/\r$//' loader/uefipl.h loader/mtkloader.c loader/start.S loader/chainboot.py tests/uefipl_test.c tests/chainboot_test.py tests/run.sh
file loader/uefipl.h tests/uefipl_test.c | head
HAKIOS_BOARD=tb375fc bash loader/build.sh 2>&1 | grep -v "unused function\|^ *[0-9]* |\|^ *| *\^\|warning generated\|warnings generated\|In file included" | tail -20
bash tests/run.sh 2>&1 | tail -25
