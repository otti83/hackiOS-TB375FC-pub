set -e
S=/mnt/<workdir>
R=/root/stage2/device-tb375fc-17
SDK=/root/stage2/gpu-user/sdk/iPhoneOS.sdk; A=/root/stage2/gpu-user/mesa-build/prefix/bin
O=/root/stage2/hk-oslogd-out; mkdir -p $O $R/package/oslogd
cp $S/hk-oslogd.mm $R/package/oslogd/hk-oslogd.mm
"$A/clang-20" -target arm64-apple-ios17.0 -isysroot "$SDK" -Oz -g0 -std=c++17 -fobjc-arc -Wall -Wextra -Wno-unused-parameter \
  -fuse-ld=lld -B"$A" -Wl,-adhoc_codesign -Wl,-dead_strip -x objective-c++ $R/package/oslogd/hk-oslogd.mm -x none \
  -lobjc -lc++ -framework Foundation -o $O/hk-oslogd 2> >(grep -v "directory not found" >&2)
python3 - $O/ent.plist <<'PY'
import plistlib,sys
open(sys.argv[1],'wb').write(plistlib.dumps({'com.apple.private.security.no-container': True,'com.apple.private.logging.admin': True,
 'com.apple.private.logging.diagnostic': True,'com.apple.private.logging.stream': True,
 'com.apple.private.amfi.can-check-trust-cache': True,
 'com.apple.private.security.storage-exempt.heritable': True,
 'com.apple.frontboard.launchapplications': True, 'com.apple.springboard.launchapplications': True,
 'com.apple.springboard.opensensitiveurl': True, 'com.apple.springboard.openurlinbackground': True}))
PY
ldid -Hsha256 -Ihk.hakios.oslogd -S$O/ent.plist $O/hk-oslogd
ldid -e $O/hk-oslogd
chmod 755 $O/hk-oslogd
python3 /root/stage2/metal-plugin-out/src/usertest/cdhash.py $O/hk-oslogd
ls -l $O/hk-oslogd; file $O/hk-oslogd 2>/dev/null || true
