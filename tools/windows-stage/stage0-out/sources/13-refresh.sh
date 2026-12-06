set -e
H=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage0-out
cp "$H"/*.sh "$H"/*.py "$D/sources/"
cd "$D" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS && sha256sum -c --quiet SHA256SUMS && echo ok
ls sources
