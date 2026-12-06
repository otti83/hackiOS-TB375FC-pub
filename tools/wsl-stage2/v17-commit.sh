set -e
export GIT_AUTHOR_NAME=HakiOS GIT_AUTHOR_EMAIL=hakios@localhost GIT_COMMITTER_NAME=HakiOS GIT_COMMITTER_EMAIL=hakios@localhost
D=/root/stage2/device-tb375fc-17
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
cd $D
git add board.toml package/Mt6897Ufs scripts/v17-menu.sh tests/mt6897_ufs_root_test.py tests/mt6897_ufs_static_test.py
git commit -q -F - <<'MSG'
v17 (R0/R2): SHNGROOT image for GPT partition hakios; Mt6897Ufs publishes its windows read-only (hakios-ufs=6)

- board.toml [userdata]: partition hakios, LUN 2, LBA 18587392..31170551 (plan B). Image built with
  UniXNU userdata (OS 6077580800 B at 1 MiB, SystemOS 3303014400 B at 0x16a600000; image fd43ee70...).
- ShengUfs 02a67a7 reused: RootWindowRead.h, RootPublication.h byte for byte; RootLayout.h with two
  local patches (name hakios, LUN 2); NativeUfsBlock window shape; the persistent Data store API
  (native_ufs_store_*), placed at the end of hakios below the 1024 MiB log reserve.
- Mode 6 opens no write window; the only writable range from now on is the Data store with
  data-persist=2 (16 GiB seed: LU2 26714104..30908407), enabled in R4.
- tests/mt6897_ufs_root_test.py (ShengUfs host tests on our headers + real manifest), static test updated.
Image loader-payload-boot_a-full-v17.bin 3fdf046f...

MSG
git log --oneline -1
cd /root/stage2/UniXNU
git add scripts/unixnu/userdata.py
git commit -q -F - <<'MSG'
userdata: name the target partition ([userdata] partition/lun) in the report; never suggest fastboot for a non-userdata partition

HakiOS local change for the TB375FC `hakios` partition.

MSG
git log --oneline -1
# mirror: the WSL device repo -> the Windows copy (LF kept), then compare
for f in $(cd $D && git ls-files package/Mt6897Ufs tests scripts/build-mt6897-ufs.py scripts/v17-menu.sh board.toml configs); do
  mkdir -p "$W/$(dirname $f)"; cp "$D/$f" "$W/$f"
done
cd $D
for f in $(git ls-files package/Mt6897Ufs tests scripts/build-mt6897-ufs.py scripts/v17-menu.sh board.toml configs); do
  cmp -s "$W/$f" "$D/$f" || echo "MIRROR DIFF $f"
done
echo "mirror checked"
git status --short | head
