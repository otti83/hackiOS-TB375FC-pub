#!/bin/bash
# Stage 2b: build the three FDs in UniXNU-Build, one after the other.
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
sed -i 's/\r$//' "$H"/*.sh "$H"/*.py
for k in ${KINDS:-repro alpha qemu-alpha}; do
  echo "== $k"
  bash "$H/51-setup-build.sh" "$k" 2>&1 | grep -E 'ALPHA_OFF|Tb375fc|applied|diff lines|build rc|error|SILICIUM_UEFI.fd'
done
echo "== stage-1d alpha (reference): 8d06b3a89b5805c06f173f28b25ee92c69850dfa12b5ae27def4965d61ca6cee"
