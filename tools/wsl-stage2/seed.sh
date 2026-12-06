set -e
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
mkdir -p /mnt/x; mountpoint -q /mnt/x || mount -t drvfs 'X:' /mnt/x
S="/mnt/x/<share>/lenovo xiaoxin pad pro/hakios-mac/out/20261130-213301-data-seed"
D=/mnt/i/hakios-build/data-seed
mkdir -p $D
cp "$S/data-seed.dbr" "$S/SHA256SUMS" "$S/build.log" $D/
cd $D && sha256sum data-seed.dbr && cat SHA256SUMS && ls -la
