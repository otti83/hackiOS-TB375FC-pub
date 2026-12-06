#!/usr/bin/env python3
r'''HakiOS v100: the MaliMetal bridge (metal-plugin/bridge) made to build against metal2vulkan 963f0e64, as AdrenoMetal's bridge does at its HEAD.
Usage: v100-bridge-port.py <metal-plugin dir>'''
import sys

b = sys.argv[1] + '/bridge/'


def patch(path, edits):
    s = open(path).read()
    for a, c in edits:
        assert s.count(a) == 1, (path, a[:90], s.count(a))
        s = s.replace(a, c, 1)
    open(path, 'w').write(s)


patch(b + 'NativeMetalBridge.rs', [
    ('LoadAction, MetalLevel,', 'LoadAction,'),
    ('    options.metal_level = Some(MetalLevel::NEWEST);\n', '    // HakiOS v100: 963f0e64 has no metal_level option (the newest level is the runtime\'s own).\n'),
])
patch(b + 'NativeMetalObjects.rs', [
    ('    MetalLevel, Origin,', '    Origin,'),
    ('        options.metal_level = Some(MetalLevel::NEWEST);\n', '        // HakiOS v100: 963f0e64 has no metal_level option (the newest level is the runtime\'s own).\n'),
    ('        options.policy.padded_reads = metal2vulkan::device::PaddedReadsPolicy::AliasWrites;\n',
     '        // HakiOS v100 (as AdrenoMetal HEAD): 963f0e64 names this policy for textures over host pages and padded rows alike.\n'
     '        options.policy.host_page_textures = metal2vulkan::device::HostPageTexturePolicy::InPlaceWrites;\n'
     '        // Metal never drops a draw for a pipeline being made; the runtime\'s default (Bounded) drops those of a pipeline not made 4.5 s after\n'
     '        // the commit, which AdrenoMetal saw as missing pieces of the screen while it compiled (AdrenoMetal HEAD, int 590aaee2).\n'
     '        options.policy.pipeline_waits = metal2vulkan::device::PipelineWaitPolicy::Exact;\n'),
    ('        out.copy_from_slice(&[w.pitched_host_images, w.pitched_host_image_refusals, w.pitched_host_image_refusals_recalled,\n'
     '                              w.shadowed_textures, w.shadow_copies, w.shadow_texels_copied_back, w.linear_passes_in_place,\n'
     '                              w.linear_passes_through_copies]);\n',
     '        // HakiOS v100: 963f0e64\'s counters, in AdrenoMetal HEAD\'s order (host-page textures in place, of them at Metal\'s row pitch, shadowed for\n'
     '        // their pitch / for no image the driver makes, textures shadowed, shadow copies in, texels copied back, host-page render-target shadows).\n'
     '        out.copy_from_slice(&[w.host_textures_in_place, w.pitched_host_images, w.host_texture_shadows_refused_pitch,\n'
     '                              w.host_texture_shadows_refused_image, w.shadowed_textures, w.shadow_copies, w.shadow_texels_copied_back,\n'
     '                              w.host_texture_shadows_render_target]);\n'),
    ('SharedEventListener::new().map_err(e("listener"))', 'Ok(SharedEventListener::new())'),
])
print('bridge: built against 963f0e64 (metal_level gone, host_page_textures InPlaceWrites, pipeline_waits Exact, texture counts, event listener)')
