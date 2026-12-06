# waitlog.sh FILE PATTERN [SECONDS]: wait until PATTERN appears in FILE (max SECONDS, default 580), then show the tail.
F=$1; P=$2; N=${3:-580}
end=$(( $(date +%s) + N ))
while [ $(date +%s) -lt $end ]; do grep -q -- "$P" "$F" 2>/dev/null && break; sleep 5; done
grep -q -- "$P" "$F" 2>/dev/null && echo "FOUND" || echo "TIMEOUT"
tail -6 "$F"
