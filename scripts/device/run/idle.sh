B=/proc/device-tree/cpus
for s in $B/idle-states/* $B/domain-idle-states/*; do
  [ -d "$s" ] || continue
  echo "== $s"
  for p in compatible entry-method; do [ -e $s/$p ] && echo "$p: $(tr '\0' ' ' < $s/$p)"; done
  for p in arm,psci-suspend-param entry-latency-us exit-latency-us min-residency-us local-timer-stop; do [ -e $s/$p ] && echo "$p: $(od -An -tx4 $s/$p 2>/dev/null | tr -s ' ')"; done
done
echo "== cpu0"; for p in cpu-idle-states power-domains enable-method; do [ -e $B/cpu@0/$p ] && echo "$p: $(od -An -tx4 $B/cpu@0/$p | tr -s ' ')"; done
ls $B 2>/dev/null | head -30
echo "== cpuidle"; for d in /sys/devices/system/cpu/cpu0/cpuidle/state*; do echo "$d $(cat $d/name) lat=$(cat $d/latency) res=$(cat $d/residency) usage=$(cat $d/usage) disable=$(cat $d/disable)"; done
cat /sys/devices/system/cpu/cpuidle/current_driver 2>/dev/null
