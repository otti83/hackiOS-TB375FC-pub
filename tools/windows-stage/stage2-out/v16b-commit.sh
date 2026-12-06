set -e
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
cp $W/package/Mt6897Ufs/PORTING.md $D/package/Mt6897Ufs/
cp $W/scripts/v16b-menu.sh $D/scripts/
sed -i 's/\r$//' $D/package/Mt6897Ufs/PORTING.md $D/scripts/v16b-menu.sh
cd $D
export GIT_AUTHOR_NAME=HakiOS GIT_AUTHOR_EMAIL=hakios@localhost GIT_COMMITTER_NAME=HakiOS GIT_COMMITTER_EMAIL=hakios@localhost
git add package/Mt6897Ufs/RingRunId.h package/Mt6897Ufs/Mt6897UfsBlock.cpp package/Mt6897Ufs/PORTING.md tests/mt6897_ring_runid_test.py scripts/v16b-menu.sh
git commit -q -F - <<'MSG'
v16b: S3 run-ID ring reader uses aligned 32-bit loads (fixes the v16 Device-memory alignment fault)

v16's findRunId memcpy'd the Device-mapped pmsg ring at an unaligned offset and panicked
(ESR 0x96000021) before any write. RingRunId.h copies the ring with aligned volatile u32 loads into
normal memory, then parses HAKIOS-RUN in time order. Host test with a faulting read32 and wrapped
rings; audit of other Device accesses in PORTING.md (all aligned single loads/stores).
Image loader-payload-boot_a-full-v16b.bin 2a7c454d...

MSG
git log --oneline -1
git status --short | head
