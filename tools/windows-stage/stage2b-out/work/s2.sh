set -x
ls /root/stage1d /root/stage1d/work-alpha /root/stage2 2>&1
cd /root/stage1d/work-alpha/tree && (git log --oneline -3; git status --short | head; git submodule status 2>/dev/null | head -30)
cd /root/stage2/UniXNU && (git log --oneline -3; git status --short | head)
ls /root/stage1c /root/stage0 2>&1 | head
cat /root/stage1c/*.txt 2>/dev/null | head -40
