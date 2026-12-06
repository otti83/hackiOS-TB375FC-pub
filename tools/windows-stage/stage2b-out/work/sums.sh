cd ~/hakios/xnu-kernel-mtk-helio
HAKIOS_BOARD=tb375fc bash loader/build.sh >/dev/null 2>&1; echo "rebuilt from f0426eb: $(sha256sum build/loader/mtkloader.bin | cut -c1-64)"
cd /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
rm -f work/*.out
find . -type f ! -name SHA256SUMS ! -path './work/*' | sort | xargs sha256sum > SHA256SUMS
wc -l SHA256SUMS; grep -E "loader-payload|2b-alpha.fd|mtkloader-payload|qemu-gic" SHA256SUMS
du -sh .
