O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
ls $O/tree/scripts | grep -E "menu|crumb|panic-screen|tb375" ; echo ==pkg; ls $O/tree/package; echo ==kits; ls $O/tree/kits
grep -n "scripts\b\|'scripts'\|package\|kits" /root/stage2/UniXNU/scripts/unixnu/tree.py 2>/dev/null | head -20; ls /root/stage2/UniXNU/scripts/unixnu/
