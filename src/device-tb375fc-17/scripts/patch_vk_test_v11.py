#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v28, gpu-test patch 2: Ken-u/MaliMetal ed4d549 usertest/vk_test.c (BSD-2-Clause-Patent) for the TB375FC's Mali-G615 (arch v11).

Mesa 26.3.1 PanVK (src/panfrost/vulkan/panvk_physical_device.c, panvk_physical_device_init) refuses arch v6, v7, v11 and v14 with
VK_ERROR_INCOMPATIBLE_DRIVER ("panvk is not well-tested on v11") unless the environment has PAN_I_WANT_A_BROKEN_VULKAN_DRIVER. MaliMetal was
written for the RK3588's G610 (v10, accepted without it), so vk_test.c sets only PANVK_DEBUG and DRM_DARWIN_TRACE. Our GPU is a G615
(GPU_ID 0xb8a31030 = PAN_PROD_ID(11, 8, 3), pan_model.c "G615"), and gpu-test runs as init with an empty environment, so the patched COPY
sets the variable next to the two it already sets, before the ICD is opened. Nothing in Mesa or in the test's logic changes.
The original file is never modified (as scripts/patch_gpu_test_g615.py does for gpu_test.c).

    patch_vk_test_v11.py SRC/vk_test.c OUT/vk_test.c
"""
import sys

OLD = '   setenv("PANVK_DEBUG", "startup", 1);\n'
NEW = ('   /* HakiOS patch 2 (scripts/patch_vk_test_v11.py): Mesa 26.3 PanVK enumerates a v11 GPU (the TB375FC G615) only with this set. */\n'
       '   setenv("PAN_I_WANT_A_BROKEN_VULKAN_DRIVER", "1", 1);\n' + OLD)

src, dst = sys.argv[1:3]
text = open(src).read()
if text.count(OLD) != 1:
    sys.exit('vk_test.c: the PANVK_DEBUG setenv was not found exactly once (MaliMetal moved?)')
text = text.replace(OLD, NEW, 1)
open(dst, 'w').write(text)
print('vk_test.c: HakiOS patch 2 applied (PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1 before the ICD dlopen) ->', dst)
