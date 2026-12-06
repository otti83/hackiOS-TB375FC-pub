W=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/.cache/xnu-work
grep -rn "SIGPdisabled" $W/osfmk $W/pexpert $W/iokit 2>/dev/null | head -30
