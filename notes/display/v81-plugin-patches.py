#!/usr/bin/env python3
r'''HakiOS v81 build-time patches (after v75..v79). Off without their boot-arg bit (mpl):
  bit 512  M2V_CLAIM=MetalHalfArithmetic,MetalHalfFma,MetalHalfConversion: metal2vulkan's device takes these measured deviations (derive.rs, Device::new: any names of M2V_CLAIM are added
           at the standing "Measured"), so a `half` fadd / fsub / fmul / fma is the device's 16-bit instruction (SPIR-V Float16 capability) and a float -> half rounding is the device's
           convert pair, instead of `float` arithmetic followed by Metal's rounding emulation. Claimed for PanVK without a measurement of Metal's results on Mali (IEEE half arithmetic
           rounds to nearest even as Metal's does): check the picture. Offline (QuartzCore's fixed_frag_lph_cph, all function constants of bit 4 and 10 on): 193 instructions without the
           claims, 190 with the half claims alone, 46 with MetalColorWrites alone (the colour-write rounding emulation is the bulk of this configuration), 40 with both.
  bit 2    (v75) MetalColorWrites, as before; v81c = bits 512 + 2.
Usage: v81-plugin-patches.py plugin <plug-in source dir>  |  rust <metal2vulkan dir>'''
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
        '    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n',
        '    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n'
        '    if (mplv & 512) setenv("M2V_CLAIM", "MetalHalfArithmetic,MetalHalfFma,MetalHalfConversion", 1);   // v81: the device\'s own 16-bit arithmetic for `half`\n', 1)])
    print('plugin: mpl bit 512 (M2V_CLAIM: half arithmetic, fma, conversion)')
elif mode == 'rust':
    patch(root + '/crates/metal2vulkan/src/device/derive.rs', [(
        '''        let deviations = super::driver_facts::deviations(&desc);
        Device::with_deviations(desc, policy, deviations)
    }
''', '''        let mut deviations = super::driver_facts::deviations(&desc);
        // HakiOS v81 (M2V_CLAIM=<names>, comma separated; boot-arg mpl bit 512 sets it): the device is taken to deviate from the others as Metal does in these
        // measured ways (the driver's release has no row for them: PanVK is not measured). An unknown name is ignored.
        if let Some(list) = std::env::var_os("M2V_CLAIM") {
            for name in list.to_string_lossy().split(',') {
                let d = match name.trim() {
                    "MetalHalfArithmetic" => DriverDeviation::MetalHalfArithmetic,
                    "MetalHalfFma" => DriverDeviation::MetalHalfFma,
                    "MetalHalfConversion" => DriverDeviation::MetalHalfConversion,
                    "MetalHalfQuantize" => DriverDeviation::MetalHalfQuantize,
                    "MetalFloatFunctions" => DriverDeviation::MetalFloatFunctions,
                    "MetalCanonicalNans" => DriverDeviation::MetalCanonicalNans,
                    "MetalFloatColorNans" => DriverDeviation::MetalFloatColorNans,
                    "MetalHalfColorNans" => DriverDeviation::MetalHalfColorNans,
                    "HalfColorOutputBits" => DriverDeviation::HalfColorOutputBits,
                    "MetalColorWrites" => DriverDeviation::MetalColorWrites,
                    _ => continue,
                };
                deviations.entry(d).or_insert(Standing::Measured);
            }
        }
        Device::with_deviations(desc, policy, deviations)
    }
''', 1)])
    print('rust: M2V_CLAIM in Device::new')
else:
    raise SystemExit('mode?')
