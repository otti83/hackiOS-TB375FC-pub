#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v31 gpu-test patch 5 (scripts/build-gpu-test.sh with ICD_IN_KERNEL=0): vk_test loads PanVK from the Metal plug-in bundle.

In v31 the ICD is no longer one of the kernel's test files (it would be carried twice: the payload's GPU addon has the same bytes inside
NativeMaliMetal.bundle, and the 64 MiB payload has room for one copy). MaliMetal ed4d549 usertest/vk_test.c:39 names
/private/var/evb10/libvulkan_panfrost.dylib; this copy names the bundle's, which UniXNU's addon mount shows under
/System/Library/Extensions (boot-arg sheng-gpu-addon=1). Only that one define changes.

    patch_vk_test_v31.py IN OUT
"""
import sys

OLD = '#define ICD_PATH "/private/var/evb10/libvulkan_panfrost.dylib"\n'
NEW = ('#define ICD_PATH "/System/Library/Extensions/NativeMaliMetal.bundle/libvulkan_panfrost.dylib"   '
       '/* HakiOS v31: the GPU addon carries the ICD */\n')


def main():
    src, dst = sys.argv[1:3]
    text = open(src).read()
    if text.count(OLD) != 1:
        sys.exit('vk_test.c: ICD_PATH not found once')
    open(dst, 'w').write(text.replace(OLD, NEW, 1))
    print('vk_test.c: ICD_PATH -> the plug-in bundle (v31)')


if __name__ == '__main__':
    main()
