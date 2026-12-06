cd ~/hakios/xnu-kernel-mtk-helio
for f in loader/uefipl.h tests/uefipl_test.c; do sed -i -E 's/\bFDT_(MAGIC|BEGIN_NODE|END_NODE|PROP|NOP|END)\b/UPL_FDT_\1/g' $f; done
grep -n "define UPL_FDT" loader/uefipl.h
HAKIOS_BOARD=tb375fc bash loader/build.sh 2>&1 | grep -E "error|warning: (?!unused)|build.sh" | grep -v "unused function" | tail -20
bash tests/run.sh 2>&1 | tail -25
