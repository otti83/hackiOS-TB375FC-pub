T=/root/stage1d/work-alpha/tree/package/UniXNUPkg/Library/UniXNULib
U=/root/stage2/UniXNU/package/UniXNUPkg/Library/UniXNULib
for f in Config.c Internal.h Main.c; do diff -u $U/$f $T/$f; done
diff -u $U/Menu.c $T/Menu.c | head -150
