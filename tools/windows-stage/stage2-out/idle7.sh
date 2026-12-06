W=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/.cache/xnu-work
grep -rn "platform_cache_idle_enter\|platform_cache_idle_exit" $W/osfmk | head
F=$(grep -rln "^platform_cache_idle_enter" $W/osfmk | head -1); echo "def in $F"
grep -n -A25 "^platform_cache_idle_enter" $F
grep -n -A12 "hakios_before_wfi" $W/osfmk/arm64/*.c $W/osfmk/arm/*.c $W/pexpert/arm/*.c 2>/dev/null | grep -v "cpu.c" | head -40
grep -rn "Idle_load_context\b" $W/osfmk/arm64/*.s | head -3
