B=/root/stage2b/work-alpha/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB
find $B/AARCH64 -path '*SiliciumPkg/Sec/Sec*' -maxdepth 6 -type d | head
D=$(find $B/AARCH64 -type d -path '*SiliciumPkg/Sec/Sec' | head -1)
ls $D $D/DEBUG $D/OUTPUT 2>/dev/null | head -40
ls $B/FV | head -30
which llvm-objdump llvm-readobj llvm-pdbutil 2>&1
