#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v27 (own, build glue): a link-only sysroot for scripts/build-gpu-test.sh.

The iPhoneOS 27.2 SDK's text stubs (.tbd) list the target `arm64e.x1-ios`, which the host's ld64.lld 18 does not know ("unknown
architecture": it refuses the whole file), and several top-level documents (libSystem) list only arm64e targets. gpu-test is an arm64
(not arm64e) program, as MaliMetal's build makes it. This copies only the stubs the link needs into OUT, with `arm64e.x1-ios` dropped from
every target list and `arm64-ios` added to every list that has `arm64e-ios` but not `arm64-ios`; the symbol lists are unchanged. The stubs
only name the symbols dyld binds at run time from the device's own libraries; nothing of the SDK is copied into the program.
The result stays in the build output (Apple content: never committed). Headers still come from the SDK itself (-isysroot SDK at compile).

    gpu-test-sdk-overlay.py SDK OUT
"""
import re
import shutil
import sys
from pathlib import Path

# libobjc.A: CoreFoundation re-exports /usr/lib/libobjc.A.dylib, which the linker looks up as usr/lib/libobjc.A.tbd.
STUBS = ['usr/lib/libSystem.tbd', 'usr/lib/libobjc.A.tbd',
         'System/Library/Frameworks/IOKit.framework/IOKit.tbd',
         'System/Library/Frameworks/CoreFoundation.framework/CoreFoundation.tbd']


def fix(match):
    items = [s.strip() for s in match.group(1).replace('\n', ' ').split(',') if s.strip()]
    items = [s for s in items if s != 'arm64e.x1-ios']
    if 'arm64e-ios' in items and 'arm64-ios' not in items:
        items.insert(0, 'arm64-ios')
    return '[ ' + ', '.join(items) + ' ]'


def main():
    sdk, out = Path(sys.argv[1]), Path(sys.argv[2])
    if out.exists():
        shutil.rmtree(out)
    for name in ['SDKSettings.json', 'SDKSettings.plist']:
        if (sdk / name).exists():
            out.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(sdk / name, out / name)
    for rel in STUBS:
        src = sdk / rel
        if not src.exists():
            continue
        text = src.read_text()
        # Only target lists ("targets: [ ... ]", possibly over several lines) are rewritten; a list of symbols never holds these names.
        new = re.sub(r'(targets:\s*)\[([^\]]*)\]', lambda m: m.group(1) + fix(re.match(r'\[(.*)\]', '[' + m.group(2) + ']', re.S)), text)
        assert 'arm64e.x1' not in new, rel
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(new)
        print('stub %s: %d target lists' % (rel, len(re.findall(r'targets:', new))))


if __name__ == '__main__':
    main()
