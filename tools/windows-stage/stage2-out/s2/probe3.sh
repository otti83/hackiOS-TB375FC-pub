U=/root/stage2/UniXNU
grep -n "SOURCE_STORAGE" $U/scripts/build-xnu-4k-baseline.sh | head -20
grep -n "tb375fc-storage\|SOURCE_STORAGE_ARCHIVE\|libTb375fc\|sheng-source-storage" $U/scripts/build-xnu-4k-baseline.sh | head
grep -n "def compile_command" -A30 $U/scripts/build-sheng-source-drivers.py | head -45
grep -n "XNU_SOURCE_STORAGE\|XNU_NATIVE_UFS\|XNU_BUILD_ARCHIVES" $U/scripts/unixnu/*.py | head
