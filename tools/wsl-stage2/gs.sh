f=/root/dsc/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64.03
for k in backlight-marketing-table backlight-calibration-parameters LmaxProduct lMinPanel IODisplayParameters BrightnessMilliNits LmidProduct force-brightness-control backlight-control; do
 echo "$k: $(grep -c -a -- "$k" $f)"
done
