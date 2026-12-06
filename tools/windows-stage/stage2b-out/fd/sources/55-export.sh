#!/bin/bash
# Stage 2b (UniXNU-Build): copy the FDs, the source diffs and the build logs to stage2b-out, and compare the builds.
set -euo pipefail
B=/root/stage2b
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
S=$D/fd/sources
F=Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
mkdir -p "$D/qemu" "$D/fd/logs"
cp "$B/work-alpha/$F" "$D/SILICIUM_UEFI-2b-alpha.fd"
cp "$B/work-qemu-alpha/$F" "$D/qemu/SILICIUM_UEFI-2b-qemu-gic-TEST-ONLY.fd"
cp "$B/stage2b-alpha-vs-stage1d-alpha.diff" "$B/stage2b-qemu-alpha-vs-stage1d-alpha.diff" "$D/fd/"
cp "$B"/logs/51-*.log "$D/fd/logs/"
for k in repro alpha qemu-alpha; do xz -9 -c "$B/logs/firmware-$k.log" > "$D/fd/logs/firmware-$k.log.xz"; done
{
  echo "== FDs"
  sha256sum /root/stage1d/work-alpha/$F "$B/work-repro/$F" "$B/work-alpha/$F" "$B/work-qemu-alpha/$F"
  echo
  echo "== stage-1d candidate B (alpha) vs the same tree rebuilt in stage 2b (work-repro), build paths mapped"
  python3 -I "$S/54-compare-fd.py" /root/stage1d/work-alpha/$F /root/stage1d/work-alpha "$B/work-repro/$F" "$B/work-repro"
  cd "$S" && python3 -I -c "
import importlib.util
s = importlib.util.spec_from_file_location('c', '54-compare-fd.py'); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
m.classify('/root/stage1d/work-alpha/$F', b'/root/stage1d/work-alpha', '$B/work-repro/$F', b'$B/work-repro')
print()
print('== work-repro vs work-alpha (the entry-argument HOB patch only), build paths mapped')
m.main.__globals__['sys'].argv = ['', '$B/work-repro/$F', '$B/work-repro', '$B/work-alpha/$F', '$B/work-alpha']
m.main()
m.classify('$B/work-repro/$F', b'$B/work-repro', '$B/work-alpha/$F', b'$B/work-alpha')
"
} | tee "$D/fd/fd-compare.txt"
