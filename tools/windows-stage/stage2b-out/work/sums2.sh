cd ~/hakios/xnu-kernel-mtk-helio
git status --short
HAKIOS_BOARD=tb375fc bash loader/build.sh >/dev/null 2>&1; echo "rebuilt from $(git rev-parse --short HEAD): $(sha256sum build/loader/mtkloader.bin | cut -c1-64)"
cd /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
grep -h -E "nonce write|PASS.*written exactly once" logs/qemu-uefi-payload/case-good.log
rm -f work/*.out
find . -type f ! -name SHA256SUMS ! -path './work/*' | sort | xargs sha256sum > SHA256SUMS
wc -l < SHA256SUMS; grep -E "loader-payload|mtkloader-payload|sec-x19" SHA256SUMS
