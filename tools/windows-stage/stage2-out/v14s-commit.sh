set -e
export GIT_AUTHOR_NAME=HakiOS GIT_AUTHOR_EMAIL=hakios@localhost GIT_COMMITTER_NAME=HakiOS GIT_COMMITTER_EMAIL=hakios@localhost
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
cp $W/tests/ufs_init_static_test.py /root/stage2/device-tb375fc-17/tests/
cp $W/scripts/v14s-menu.sh /root/stage2/device-tb375fc-17/scripts/
cd /root/stage2/xnu-hakios; git branch --show-current; git add -A
git commit -q -m "v14s: S1 read-only UFS diagnostics (UFS-REUSE-PLAN S1)

hakios-ufs=2 probe: after fDeviceInit and before the GPT reads, log CAP/MCQCAP/AHIT/HCS, local and peer
PA attributes (lanes, gears, power mode; DME_GET / DME_PEER_GET only), and the device, geometry and LU2 unit
descriptors (QUERY READ DESCRIPTOR only). Diagnostics only: generic JEDEC/UniPro queries, IDs from Linux
headers used as reference. Kernel 3f8a7984; image f86f9bd4.

git log --oneline -1
cd /root/stage2/device-tb375fc-17; git add -A
git commit -q -m "v14s: gen14s.py, S1 static checks, v14s menu

git log --oneline -1; git show --stat HEAD | tail -8
