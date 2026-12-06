O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
B=$O/tree/build/mt6897-ufs
llvm-nm -u $B/libMt6897Ufs.a | grep -v ":$" | sort -u | sed 's/^ *U //' > /tmp/undef.txt
llvm-nm --defined-only $O/kernel/kernel.macho | awk '{print $3}' | sort -u > /tmp/kdef.txt
echo "undefined: $(wc -l < /tmp/undef.txt)"; echo "== not defined in the current kernel:"; comm -23 /tmp/undef.txt /tmp/kdef.txt
echo "== late init symbols"; llvm-nm $B/*.o | grep "GLOBAL__sub_I"
echo "== mod_init sections"; for f in $B/*.o; do echo "$(basename $f): $(llvm-objdump --section-headers $f | grep -c mod_init)"; done
echo "== write paths present?"; llvm-nm $B/libMt6897Ufs.a | grep -i "hostWrite4k\|hostStoreOpen\|hostLogOpen\|hostSyncCache\|hostRpmb" || echo none
