#!/usr/bin/env python3
r'''HakiOS v103 (V103_REFUSE=1): the bridge's device refuses rebinds, so its encoders log no calls for a re-encoding (DeviceShared::logs_calls is
!refuse_rebinds && rebinds.any()). AdrenoMetal's bridge does the same (device.refuse_rebinds()); our bridge makes no rebind or detach call.
Static audit 2026-12-05 (reviewer). Usage: v103-bridge.py <metal-plugin dir> (the 720ef1ce bridge only).'''
import sys

p = sys.argv[1] + '/bridge/NativeMetalObjects.rs'
s = open(p).read()
anchor = '        options.shader_cache = metal2vulkan_runtime::ShaderCacheOptions::in_directory(cache.to_string_lossy().into_owned());\n'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + '        // HakiOS v103: no rebind is ever asked of this device, so its encoders keep no call log for one (DeviceOptions::refuse_rebinds).\n'
                              '        options.refuse_rebinds = true;\n', 1)
open(p, 'w').write(s)
print('v103: bridge device refuses rebinds')
