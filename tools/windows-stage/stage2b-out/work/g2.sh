cd ~/hakios/xnu-kernel-mtk-helio
git diff -U0 | grep -E '^(-[^-]|@@|\+\+\+)' | grep -v '^@@' ; echo; git diff -U0 loader/mtkloader.c | grep '^@@'
