T=/root/stage1d/work-alpha/tree
U=/root/stage2/UniXNU
ls $T $T/package $T/drivers 2>&1 | head
echo "== diff package"
diff -rq $U/package $T/package | head -40
echo "== diff DarwinBoot"
diff -rq $U/drivers/DarwinBoot $T/drivers/DarwinBoot | head -20
cd $U/drivers/DarwinBoot && git log --oneline -1
