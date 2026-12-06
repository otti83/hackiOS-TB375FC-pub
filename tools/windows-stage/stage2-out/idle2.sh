W=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/.cache/xnu-work
F=$W/osfmk/arm64/cpu.c
sed -n 486,648p $F
echo =========== machine_idle_init
sed -n 1155,1200p $F
echo =========== idle_enable refs
grep -rn "idle_enable" $W/osfmk/arm $W/osfmk/arm64 $W/pexpert 2>/dev/null | head -20
