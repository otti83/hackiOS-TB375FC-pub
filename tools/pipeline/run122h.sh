set -e
test -s /root/stage2/hk-addon-v122g-debug/texture-log
S=/mnt/<workdir>
R=/root/stage2/device-tb375fc-17; G=/root/stage2/gpu-test-out; LOG=/root/stage2/logs
sed -e "s/-framework Foundation/-framework Foundation -framework ImageIO -framework CoreGraphics -framework IOSurface/; s/'com.apple.springboard.openurlinbackground': True/'com.apple.springboard.openurlinbackground': True, 'com.apple.QuartzCore.global-capture': True, 'com.apple.QuartzCore.displayable-context': True/" $S/b95d116.sh > /tmp/b122.sh; bash /tmp/b122.sh | tail -2
cp /root/stage2/hk-oslogd-out/hk-oslogd /root/stage2/hk-addon-v96/usrbin/IOMFB_FDR_Loader; chmod 755 /root/stage2/hk-addon-v96/usrbin/IOMFB_FDR_Loader
cd $R
mapfile -t HASHES < <(sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*page shift 12, hash type 2.*$/\1/p' $G/manifest.txt)
D=$(python3 /root/stage2/metal-plugin-out/src/usertest/cdhash.py /root/stage2/hk-oslogd-out/hk-oslogd | sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*page shift 12, hash type 2.*$/\1/p')
echo "$D" | grep -qx '[0-9a-f]\{40\}'
T=/root/stage2/rootfs-out/gpu-owner-trust-v117.bundle
python3 scripts/gpu-test-trust-bundle.py /root/stage2/UniXNU /root/stage2/rootfs-out/ipsw-trust.bundle $T "${HASHES[@]}" $D c41d4e3185cc47d752ce6287e6b9d4058651e964 > $LOG/309b-trust-v122h.log 2>&1
NEW=$(sha256sum $T | cut -c1-64); OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml; grep -q "$NEW" board.toml
git add board.toml package/oslogd && git commit -q -m "v122h: hk-oslogd surface textures of the render server log, SpringBoard and runningboardd rows by words (snapshot, failure, termination, gesture), crash reports of the boot, row shares rebalanced, diagnostic

echo TOK
TAG=v122h KLOG=309-kernel-v122h CN=356 SKIPP=1 ADIRS="daemons /root/stage2/hk-addon-v96/daemons usrbin /root/stage2/hk-addon-v96/usrbin debug /root/stage2/hk-addon-v122g-debug" MDEL='mlogoff=31 hch=1 hsa=1 hbd=12 htsyn=150 htpg=20' MADD=' mlogoff=23 hosl=1 hulog=289' bash $S/fps117.sh 2>&1 | tail -3
