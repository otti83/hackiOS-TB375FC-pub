#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v29, gpu-test patch 3: diagnostics in Ken-u/MaliMetal ed4d549 usertest/vk_test.c (BSD-2-Clause-Patent), applied to the copy that
scripts/patch_vk_test_v11.py already made (patch 2). Only test code changes; Mesa, the ICD and the shader stay as they are.

v28 on the device: the compute dispatch "finished" (vkWaitForFences 0) but 1008 of 1024 words still held the CPU's 0xdeadbeef, exactly one
cache line (16 words) right, d[0..7] wrong. When the first check fails, the patched test now (all in the same process, one boot):
  D1  the line map of what is right (64 lines of 16 words), again 200 ms later, again after DC CIVAC over the mapping
      (a slow GPU, a CPU-side stale line?);
  D2  "hakios-diag regs": the kernel dumps the shader/stack/L2 power, coherency, L2_CONFIG, fault and AS registers (HakiOS Mali patch 2);
  D3  "hakios-diag flush": the kernel cleans + invalidates the GPU's L2 and load/store caches with GPU_CMD, the test reads again
      (were the results sitting in the GPU's L2?);
  D4  the same dispatch again into the same buffer (repeatable? the same line?);
  D5  "hakios-diag leaf=2" + a NEW buffer (bound GPU-uncached, as the kernel API tests that pass): did every invocation run?
  D6  "hakios-diag memattr=4c4c4c4c9c4c8f4c" (index 1 write-back with SH_MIDGARD_INNER, Panthor's non-coherent translation, instead of
      Ken-u's 0x9f SH_CPU_INNER) + the first buffer again.
A verdict line follows. If D6 or D5 gave a right result, that setting is kept and the test goes on as MaliMetal wrote it (host-pointer
import, graphics, benches); otherwise it ends with exit 1 as in v28. The "hakios-diag" lines need boot-arg mali-diag=1 (entry g of v29);
without it the kernel only logs them and D3/D5/D6 show what v28 would.

    patch_vk_test_v29.py IN/vk_test.c OUT/vk_test.c      (IN may be OUT)
"""
import sys

INC_OLD = '#include "usertest.h"\n'
INC_NEW = INC_OLD + '''
/* HakiOS gpu-test patch 3 (scripts/patch_vk_test_v29.py): the diagnostics talk to the kernel through MALI_LOG. */
#include <IOKit/IOKitLib.h>
#include "mali_uapi.h"
'''

HELPERS_OLD = 'int vk_test(void)\n{\n'
HELPERS_NEW = r'''/* ---- HakiOS gpu-test patch 3 (v29): what a failed compute result says. */
static io_connect_t diag_conn;

/* A "hakios-diag <what>" line to the kernel (Mali MALI_LOG; HakiOS Mali patch 2 acts on it when boot-arg mali-diag=1 is set). */
static void mali_diag(const char *what)
{
   if (!diag_conn) {
      io_service_t svc = IOServiceGetMatchingService(MACH_PORT_NULL, IOServiceMatching(MALI_SERVICE));
      kern_return_t kr = svc ? IOServiceOpen(svc, mach_task_self(), 0, &diag_conn) : KERN_FAILURE;
      if (svc)
         IOObjectRelease(svc);
      if (kr != KERN_SUCCESS) {
         say("vk-test: diag: cannot open %s (%#x): '%s' not sent", MALI_SERVICE, kr, what);
         diag_conn = 0;
         return;
      }
   }
   struct mali_log_in in;
   memset(&in, 0, sizeof in);
   snprintf(in.text, sizeof in.text, "hakios-diag %s", what);
   kern_return_t kr = IOConnectCallStructMethod(diag_conn, MALI_LOG, &in, sizeof in, NULL, NULL);
   say("vk-test: diag: sent '%s' to the kernel (%#x)", what, kr);
}

/* Words wrong of d[i] = i * i + 7; the 64 lines of 16 words (64 bytes) that are all right / partly right; how many are still 0xdeadbeef. */
static unsigned diag_report(const char *label, const volatile uint32_t *p)
{
   uint64_t all_right = 0, any_right = 0;
   unsigned bad = 0, beef = 0, first_right = UINT32_MAX, other_at = UINT32_MAX, other_value = 0;
   for (uint32_t line = 0; line < COUNT / 16; line++) {
      unsigned right = 0;
      for (uint32_t k = 0; k < 16; k++) {
         const uint32_t i = line * 16 + k, v = p[i];
         if (v == i * i + 7u) {
            right++;
            if (first_right == UINT32_MAX)
               first_right = i;
         } else {
            bad++;
            if (v == 0xdeadbeef)
               beef++;
            else if (other_at == UINT32_MAX) {
               other_at = i;
               other_value = v;
            }
         }
      }
      if (right == 16)
         all_right |= 1ull << line;
      if (right)
         any_right |= 1ull << line;
   }
   say("vk-test: diag [%s]: %u of %u words wrong (%u still 0xdeadbeef, %u other); lines all right %#018llx, partly right %#018llx; "
       "first right word %d, first other value %d = %#x",
       label, bad, COUNT, beef, bad - beef, (unsigned long long)all_right, (unsigned long long)any_right,
       first_right == UINT32_MAX ? -1 : (int)first_right, other_at == UINT32_MAX ? -1 : (int)other_at, other_value);
   return bad;
}

struct diag_vk {
   VkDevice dev;
   VkQueue queue;
   VkFence fence;
   VkPipeline pipeline;
   VkPipelineLayout pl;
   VkDescriptorSet ds;
   const VkCommandBufferAllocateInfo *cbai;
   const VkCommandBufferBeginInfo *cbbi;
   PFN_vkAllocateCommandBuffers alloc_cb;
   PFN_vkBeginCommandBuffer begin_cb;
   PFN_vkCmdBindPipeline bind_pipe;
   PFN_vkCmdBindDescriptorSets bind_ds;
   PFN_vkCmdDispatch dispatch;
   PFN_vkEndCommandBuffer end_cb;
   PFN_vkResetFences reset_fences;
   PFN_vkQueueSubmit submit;
   PFN_vkWaitForFences wait;
};

/* The test's dispatch once more (a new command buffer, the descriptor set as it is now) into `target`, filled with 0xdeadbeef first. */
static unsigned diag_dispatch(const struct diag_vk *v, const char *label, volatile uint32_t *target)
{
   for (uint32_t i = 0; i < COUNT; i++)
      target[i] = 0xdeadbeef;
   VkCommandBuffer cb;
   VkResult r = v->alloc_cb(v->dev, v->cbai, &cb);
   if (r == VK_SUCCESS)
      r = v->begin_cb(cb, v->cbbi);
   if (r == VK_SUCCESS) {
      v->bind_pipe(cb, VK_PIPELINE_BIND_POINT_COMPUTE, v->pipeline);
      v->bind_ds(cb, VK_PIPELINE_BIND_POINT_COMPUTE, v->pl, 0, 1, &v->ds, 0, NULL);
      v->dispatch(cb, COUNT / 64, 1, 1);
      r = v->end_cb(cb);
   }
   if (r == VK_SUCCESS)
      r = v->reset_fences(v->dev, 1, &v->fence);
   if (r == VK_SUCCESS) {
      const VkSubmitInfo si = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
      r = v->submit(v->queue, 1, &si, v->fence);
   }
   if (r == VK_SUCCESS)
      r = v->wait(v->dev, 1, &v->fence, VK_TRUE, 20ull * 1000000000ull);
   say("vk-test: diag [%s]: dispatch -> %d", label, (int)r);
   return r == VK_SUCCESS ? diag_report(label, target) : COUNT;
}

int vk_test(void)
{
'''

CHECK_OLD = '''   say("vk-test: compute result: %u of %u words wrong", bad, COUNT);
'''
CHECK_NEW = CHECK_OLD + r'''   /* HakiOS gpu-test patch 3 (v29): find out why, and go on with a setting that works. */
   if (bad) {
      DLOAD(diag_reset_fences, vkResetFences)
      const struct diag_vk dv = {dev, queue, fence, pipeline, pl, ds, &cbai, &cbbi, alloc_cb, begin_cb, cmd_bind_pipe, cmd_bind_ds,
                                 cmd_dispatch, end_cb, diag_reset_fences, queue_submit, wait_fences};
      const unsigned d_first = diag_report("D1 right after the fence (v28's buffer: GPU write-back mapping)", out);
      usleep(200000);
      diag_report("D1 200 ms later", out);
      sys_dcache_flush((void *)(uintptr_t)out, COUNT * 4);
      diag_report("D1 after DC CIVAC over the CPU mapping", out);
      mali_diag("regs");
      mali_diag("flush");
      const unsigned d_flush = diag_report("D3 after the kernel's GPU_CMD clean+invalidate of L2 and LSC", out);
      const unsigned d_again = diag_dispatch(&dv, "D4 same dispatch again, same buffer", out);
      mali_diag("regs");

      /* D5: a second buffer, bound while the kernel maps client buffers GPU-uncached. */
      unsigned d_nc = COUNT;
      VkBuffer nc_buffer = VK_NULL_HANDLE;
      VkDeviceMemory nc_memory = VK_NULL_HANDLE;
      volatile uint32_t *nc_out = NULL;
      mali_diag("leaf=2");
      if (create_buffer(dev, &bci, NULL, &nc_buffer) == VK_SUCCESS && alloc_mem(dev, &mai, NULL, &nc_memory) == VK_SUCCESS &&
          bind_buf(dev, nc_buffer, nc_memory, 0) == VK_SUCCESS && map_mem(dev, nc_memory, 0, VK_WHOLE_SIZE, 0, (void **)&nc_out) == VK_SUCCESS) {
         const VkDescriptorBufferInfo nc_dbi = {.buffer = nc_buffer, .offset = 0, .range = VK_WHOLE_SIZE};
         const VkWriteDescriptorSet nc_wds = {.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = ds, .dstBinding = 0, .descriptorCount = 1,
                                              .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = &nc_dbi};
         update_ds(dev, 1, &nc_wds, 0, NULL);
         d_nc = diag_dispatch(&dv, "D5 new buffer bound GPU-uncached (leaf=2)", nc_out);
      } else {
         say("vk-test: diag [D5]: could not make the second buffer");
      }
      mali_diag("leaf=0");

      /* D6: the first buffer again (bound write-back) with AS_MEMATTR index 1 = 0x8f (SH_MIDGARD_INNER) instead of 0x9f. */
      update_ds(dev, 1, &wds, 0, NULL);
      mali_diag("memattr=4c4c4c4c9c4c8f4c");
      const unsigned d_midgard = diag_dispatch(&dv, "D6 first buffer, memattr index 1 = 0x8f", out);
      const char *fix = "none";
      if (!d_midgard) {
         fix = "memattr 0x4c4c4c4c9c4c8f4c (kept)";
      } else {
         mali_diag("memattr=4c4c4c4c9c4c9f4c");
         if (!d_nc) {
            mali_diag("leaf=2");
            fix = "GPU-uncached client buffers (leaf=2, kept)";
         }
      }
      say("vk-test: diag verdict: v28 dispatch %u wrong, after the kernel flush %u, again %u, GPU-uncached %u, memattr 0x8f %u -> going on with: %s",
          d_first, d_flush, d_again, d_nc, d_midgard, fix);
      if (strcmp(fix, "none"))
         bad = 0;
   }
'''


def main():
    src, dst = sys.argv[1:3]
    text = open(src).read()
    if 'PAN_I_WANT_A_BROKEN_VULKAN_DRIVER' not in text:
        sys.exit('vk_test.c: patch 2 (scripts/patch_vk_test_v11.py) must be applied first')
    for old, new in ((INC_OLD, INC_NEW), (HELPERS_OLD, HELPERS_NEW), (CHECK_OLD, CHECK_NEW)):
        if text.count(old) != 1:
            sys.exit('vk_test.c: anchor not found exactly once (MaliMetal moved?): ' + old.strip()[:60])
        text = text.replace(old, new, 1)
    open(dst, 'w').write(text)
    print('vk_test.c: HakiOS patch 3 applied (v29 compute diagnostics D1-D6) ->', dst)


if __name__ == '__main__':
    main()
