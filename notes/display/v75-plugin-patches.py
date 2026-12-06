#!/usr/bin/env python3
r'''HakiOS v75 build-time patches for the Metal plug-in (called by scripts/build-metal-plugin.sh after the v57/v59 ones):
  plugin   boot-arg mpl is now a bit mask: 1 = pass log (window htsyn+10 .. htsyn+15 s of uptime, up to 500 "pl:" lines), 2 = M2V_METAL_COLOR_WRITES=1
           (the PanVK profile takes MetalColorWrites: no per-channel rounding emulation), 4 = NATIVE_METAL_SKIP_PIPELINE=apply_apl_dimming./p3_clamp./luma_boost.
           (the post-processing draws are left out; this changes what is displayed). mpl=0 or absent: nothing changes.
  frontend the pass-log line limit 300 -> 500; a pipeline is also skipped when its FRAGMENT FUNCTION name matches NATIVE_METAL_SKIP_PIPELINE.
  rust     metal2vulkan derive.rs: VkProperty::MetalColorWrites is also taken when the environment variable M2V_METAL_COLOR_WRITES is set.
Usage: v75-plugin-patches.py plugin|frontend <plug-in source dir>  |  rust <metal2vulkan dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b)
    open(path, 'w').write(s)


if mode == 'plugin':
    patch(root + '/NativeMaliMetalPlugin.mm', [(
        '    if (hakios_bootarg_val("mpl", v, sizeof v) && v[0] == \'1\') {\n'
        '        int synth = 240;\n',
        '    const int mplv = hakios_bootarg_val("mpl", v, sizeof v) ? atoi(v) : 0;   // v75: bit mask\n'
        '    if (mplv & 2) setenv("M2V_METAL_COLOR_WRITES", "1", 1);   // metal2vulkan derive.rs: the device is taken to store Metal\'s codes (no rounding emulation)\n'
        '    if (mplv & 4) setenv("NATIVE_METAL_SKIP_PIPELINE", "apply_apl_dimming./p3_clamp./luma_boost.", 1);   // front end: those draws are left out\n'
        '    if (mplv & 1) {\n'
        '        int synth = 240;\n', 1), (
        'snprintf(w, sizeof w, "%d.8:%d.0", synth, synth + 3);',
        'snprintf(w, sizeof w, "%d:%d", synth + 11, synth + 16);   // v89: 161..166 s (the full-screen blur command buffer);   // v75: the paging window (htsyn=150 htpg=20: the swipes run from 150 s on)', 1)])
    print('plugin: mpl bit mask (1 pass log in htsyn+10..+15, 2 MetalColorWrites, 4 skip post-processing)')
elif mode == 'frontend':
    patch(root + '/frontend/NativeBridgeMetalFrontend.mm', [
        ('plines.load(std::memory_order_relaxed)<300', 'plines.load(std::memory_order_relaxed)<500', 1),
        ('plines.fetch_add(1,std::memory_order_relaxed)<300', 'plines.fetch_add(1,std::memory_order_relaxed)<500', 1),
        ('state.skipDraws=skipPipelineLabel(d.label);',
         'state.skipDraws=skipPipelineLabel(d.label) || (d.fragmentFunction.name && skipPipelineLabel(d.fragmentFunction.name));   // v75: also by fragment function name', 1)])
    print('frontend: pass log 500 lines, skip by fragment function name')
elif mode == 'rust':
    patch(root + '/crates/metal2vulkan/src/device/derive.rs', [(
        '    if deviations.contains_key(&DriverDeviation::MetalColorWrites) {\n'
        '        properties.insert(VkProperty::MetalColorWrites);\n',
        '    // HakiOS v75 (opt-in A/B, boot-arg mpl bit 1): the device is taken to store Metal\'s codes, which skips the rounding emulation of every\n'
        '    // fragment write to a normalized or half-float attachment (and takes the premultiplied form of the rotated blends); tie-rounding may differ by one code.\n'
        '    if deviations.contains_key(&DriverDeviation::MetalColorWrites) || std::env::var_os("M2V_METAL_COLOR_WRITES").is_some() {\n'
        '        properties.insert(VkProperty::MetalColorWrites);\n', 1)])
    print('rust: M2V_METAL_COLOR_WRITES in derive.rs')
else:
    raise SystemExit('mode?')
