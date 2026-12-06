#!/usr/bin/env python3
r'''HakiOS v100: the HakiOS / MaliMetal metal2vulkan patches ported to upstream 963f0e64 (AdrenoMetal c2847ce's base).
Usage: v100-m2v-port.py <metal2vulkan tree at 963f0e64 with AdrenoMetal HEAD's bridge/patches applied>
  v57   M2V_MAX_QUEUES (boot-arg mq=1) limits the round robin's VkQueues.
  v75   M2V_METAL_COLOR_WRITES (mpl bit 2): the device is taken to store Metal's codes.
  v78   M2V_PASSTIME (mpl bit 64): pass_time.rs and its hooks; M2V_NO_SRGB_TWIN (mpl bit 32) in plan_held. (The imgm image log is not ported.)
  The image log of v76 (mpl bit 8) and its opt-ins (bit 16, unused) are not ported. MaliMetal 0100 (YCbCr memo) and 0101 (device YCbCr
  filter) are not ported: upstream reworked YCbCr reads (see the end).'''
import re
import sys

root = sys.argv[1]
rt = root + '/crates/metal2vulkan-runtime/src/'


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b, 1)
    open(path, 'w').write(s)


# v57
patch(rt + 'device/create.rs', [(
    '        .clamp(LEAST_QUEUES as usize, ROUND_ROBIN_CEILING as usize)\n        .min(order.len());\n',
    '        .clamp(LEAST_QUEUES as usize, ROUND_ROBIN_CEILING as usize)\n        .min(order.len())\n'
    '        // HakiOS v57/v100: M2V_MAX_QUEUES (1..) takes fewer VkQueues for the round robin (boot-arg mq=1: one CSF group).\n'
    '        .min(std::env::var("M2V_MAX_QUEUES").ok().and_then(|v| v.parse::<usize>().ok()).filter(|&n| n >= 1).unwrap_or(usize::MAX));\n', 1)])
print('v57: M2V_MAX_QUEUES')

# v75
patch(root + '/crates/metal2vulkan/src/device/derive.rs', [(
    '    if deviations.contains(&DriverDeviation::MetalColorWrites) {\n        properties.insert(VkProperty::MetalColorWrites);\n',
    '    // HakiOS v75/v100 (mpl bit 2): the device is taken to store Metal\'s codes (no rounding emulation of the fragment writes).\n'
    '    if deviations.contains(&DriverDeviation::MetalColorWrites) || std::env::var_os("M2V_METAL_COLOR_WRITES").is_some() {\n'
    '        properties.insert(VkProperty::MetalColorWrites);\n', 1)])
print('v75: M2V_METAL_COLOR_WRITES')

# v78: pass_time.rs from the v78 script, hooks, the shadows without an sRGB twin
v78 = open('/root/stage2/device-tb375fc-17/scripts/v78-plugin-patches.py').read()
body = re.search(r"PASS_TIME_RS = r'''(.*?)'''", v78, re.S).group(1)
open(rt + 'pass_time.rs', 'w').write(body)
patch(rt + 'lib.rs', [('mod gpu_time;\n', 'mod gpu_time;\nmod pass_time;   // HakiOS v78\n', 1)])
patch(rt + 'render/pass_steps.rs', [
    ('        let positioned = self.instances.get(index).and_then(|i| i.positioned);\n',
     '        // HakiOS v78: the GPU time of a big pass (M2V_PASSTIME): its start timestamp, outside the render pass.\n'
     '        // SAFETY: the caller\'s contract: `command_buffer` records outside a render pass.\n'
     '        unsafe { crate::pass_time::begin(raw, command_buffer, index, self.render_area.extent) };\n'
     '        let positioned = self.instances.get(index).and_then(|i| i.positioned);\n', 1),
    ('        // SAFETY: the caller\'s contract.\n        unsafe {\n            let reformat = self\n',
     '        // SAFETY: the caller\'s contract.\n        unsafe {\n            crate::pass_time::end(raw, command_buffer, index);   // HakiOS v78\n            let reformat = self\n', 1),
])
patch(rt + 'device/mod.rs', [(
    '        let timing = Timing::new(\n            timestamp_bits,\n            limits.timestamp_period,\n',
    '        crate::pass_time::set_period(limits.timestamp_period);   // HakiOS v78\n'
    '        let timing = Timing::new(\n            timestamp_bits,\n            limits.timestamp_period,\n', 1)])
s = open(rt + 'image_plan.rs').read()
a = '    if let Some(twin) = srgb_twin(pf) {\n'
first = s.index(a)
assert s.index('fn plan_held(') < first < s.index('fn word_samples(')
s = s[:first] + '    if let Some(twin) = srgb_twin(pf).filter(|_| !hakios_no_twin(usage, layout)) {\n' + s[first + len(a):]
s += '''
/// HakiOS v78 (M2V_NO_SRGB_TWIN, boot-arg mpl bit 32): a private 2D colour texture of one level whose Metal usage is exactly `RenderTarget | ShaderRead` and of at least
/// 2 Mpx (the display surfaces' shadows) lists no sRGB twin view, so its image is not `MUTABLE_FORMAT` and a driver that compresses images may compress it (PanVK: AFBC).
fn hakios_no_twin(usage: TextureUsage, layout: &TextureLayout) -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    let wanted = TextureUsage::RENDER_TARGET | TextureUsage::SHADER_READ;
    *ON.get_or_init(|| std::env::var_os("M2V_NO_SRGB_TWIN").is_some())
        && usage.contains(wanted)
        && usage.difference(wanted).is_empty()
        && layout.texture_type == TextureType::Type2D
        && layout.levels == 1
        && layout.layers == 1
        && layout.samples <= 1
        && u64::from(layout.extent[0]) * u64::from(layout.extent[1]) >= 2_000_000
}
'''
open(rt + 'image_plan.rs', 'w').write(s)
print('v78: pass_time.rs, hooks, no sRGB twin for the shadows')

# MaliMetal 0101 is not ported: 963f0e64 no longer emulates Metal's YCbCr filter in the fragment function (ycbcr_variant / RuntimeFact::YCbCrTexture are
# gone; two-plane textures are read in place, ycbcr_in_place_variant), so there is nothing for M2V_YCBCR_FILTER=device to switch off.
