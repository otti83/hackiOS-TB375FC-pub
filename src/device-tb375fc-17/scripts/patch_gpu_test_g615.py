#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v27, gpu-test patch 1: Ken-u/MaliMetal ed4d549 usertest/gpu_test.c (BSD-2-Clause-Patent) for the TB375FC's Mali-G615.

gpu_test.c:129 accepts only the Mali-G610's GPU_ID (0xa8670005, RK3588). Our GPU reads GPU_ID 0xb8a31030 (device-read through GPUEB,
v24/v25 run, commit bcab7a7). With the G610-only CHECK the test counts one failure and never reaches the Vulkan part (gpu_test.c:281).
The patched copy accepts our id and keeps the G610 id as a fallback, so the same file still passes on the board it was written for.
The original file is never modified: this writes a patched COPY (as package/Mali/patch_mali_mt6897.py does for Mali.cpp).

    patch_gpu_test_g615.py SRC/gpu_test.c OUT/gpu_test.c
"""
import sys

OLD = 'CHECK(kr == KERN_SUCCESS && info.gpu_id == 0xa8670005, "DEV_QUERY");'
NEW = ('/* HakiOS patch 1 (scripts/patch_gpu_test_g615.py): 0xb8a31030 = the TB375FC Mali-G615 (MT6897, device-read); 0xa8670005 = the G610 of the original. */\n'
       '   CHECK(kr == KERN_SUCCESS && (info.gpu_id == 0xb8a31030 || info.gpu_id == 0xa8670005), "DEV_QUERY");')

src, dst = sys.argv[1:3]
text = open(src).read()
if text.count(OLD) != 1:
    sys.exit('gpu_test.c: the G610 GPU_ID check was not found exactly once (MaliMetal moved?)')
text = text.replace(OLD, NEW, 1)
open(dst, 'w').write(text)
print('gpu_test.c: HakiOS patch 1 applied (GPU_ID 0xb8a31030 accepted, 0xa8670005 kept) ->', dst)
