#!/usr/bin/env python3
r'''HakiOS v100c: MaliMetal 0101's effect on metal2vulkan 963f0e64. With M2V_YCBCR_FILTER=device (boot-arg mali-ycbcr-filter=device, the plug-in sets it),
a two-plane YCbCr texture keeps its converted image alone: no planes read in place, so a linear sample of it is the device's own filter of the converted
image instead of the fragment function's 4-tap texel-buffer conversion and filter (lower/sampler/in_place.rs). v100b paged at 24.6 fps, 43.1 fps with the
YCbCr wallpaper draws left out (mali-skip-format=500). Usage: v100c-ycbcr.py <metal2vulkan tree>'''
import sys

p = sys.argv[1] + '/crates/metal2vulkan-runtime/src/texture/ycbcr_image.rs'
s = open(p).read()
old = ('    ) -> Result<PlanesInPlace, KeptImage> {\n'
       '        let profile = self.compile_device().profile();\n'
       '        if !profile.reads_ycbcr_planes_in_place() {\n'
       '            return Err(KeptImage::Device);\n'
       '        }\n')
new = ('    ) -> Result<PlanesInPlace, KeptImage> {\n'
       '        let profile = self.compile_device().profile();\n'
       '        // HakiOS v100c (MaliMetal 0101 on 963f0e64): M2V_YCBCR_FILTER=device keeps the converted image alone, which the device samples with its own\n'
       '        // filter, instead of the fragment function reading the planes in place (a 4-tap conversion and filter per sample: 34 ms paging frames).\n'
       '        static DEVICE_FILTER: std::sync::OnceLock<bool> = std::sync::OnceLock::new();\n'
       '        if *DEVICE_FILTER.get_or_init(|| std::env::var("M2V_YCBCR_FILTER").is_ok_and(|v| v == "device")) {\n'
       '            return Err(KeptImage::Device);\n'
       '        }\n'
       '        if !profile.reads_ycbcr_planes_in_place() {\n'
       '            return Err(KeptImage::Device);\n'
       '        }\n')
assert s.count(old) == 1, s.count(old)
open(p, 'w').write(s.replace(old, new, 1))
print('v100c: M2V_YCBCR_FILTER=device keeps the converted YCbCr image alone')
