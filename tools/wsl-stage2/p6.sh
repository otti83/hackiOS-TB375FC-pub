cd /root/stage2/UniXNU
grep -rn -i "data-persist\|data_persist\|persistent store\|store window" docs/guide/*.md docs/concepts/*.md 2>/dev/null | head -20
echo ====
grep -rln "native_ufs_store_open" --include=*.cpp --include=*.c --include=*.h . 2>/dev/null | grep -v "^./out" | head
echo ====
grep -rn -i "seed" docs/concepts/userdata.md docs/guide/userdata.md 2>/dev/null | head -10
grep -rn "packed_data_ramdisk\|data_ramdisk" scripts/unixnu/payload.py | head -10
