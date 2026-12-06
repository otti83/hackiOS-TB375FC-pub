W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
cd $D || exit 1
for f in $(git ls-files package/Mt6897Ufs tests scripts/build-mt6897-ufs.py board.toml configs); do
  [ -f "$W/$f" ] || { echo "MISSING-IN-MIRROR $f"; continue; }
  sed 's/\r$//' "$W/$f" | diff -q - <(git show HEAD:$f | sed 's/\r$//') >/dev/null || echo "DIFF $f"
done
git status --short
