#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v30, gpu-test patch 3 (v30 form; replaces scripts/patch_vk_test_v29.py in the build) and patch 4: diagnostics in Ken-u/MaliMetal
ed4d549 usertest/vk_test.c and usertest/vk_gfx.c (BSD-2-Clause-Patent). vk_test.c must already carry patch 2 (scripts/patch_vk_test_v11.py).
Only test code changes; Mesa, the ICD and the shaders stay as they are.

Patch 3, v30 form (vk_test.c; notes/gpu/v30-build.md). The kernel now starts with memattr index 1 = 0x8f (HakiOS Mali patch 2, item 9),
so the compute check is expected to pass and D1-D6 not to run. When it still fails, they run as in v29 with reviewer's v29 review folded in:
  - a dispatch that does not finish (vkWaitForFences != VK_SUCCESS) skips every later dispatch step (the queue may be stuck);
  - D5: the leaf=0 reset always follows leaf=2 (also when the second buffer could not be made); the second buffer is not freed
    (it goes with the device), which the log says;
  - D6 is two steps: D6a "memattr=same" (the address spaces re-programmed with the value they already have: the control that separates
    the effect of re-programming + flushing from the value), D6b "memattr=4c4c4c4c8c4c8f4c" (Panthor's non-coherent translation);
  - the kernel refuses (prints only) a memattr change when its flush failed or the GPU is still ACTIVE (HakiOS Mali patch 2, item 10).
Patch 4 (vk_gfx.c). v29: the graphics fence timed out (vkWaitForFences -> VK_TIMEOUT) with no fault. On a timeout the test now sends
"hakios-diag cs" (the kernel dumps every resident CSG/CS: req/ack, the stream status words, faults, the tiler heap words, the ring, the
job, the heaps, the power/fault registers; HakiOS Mali patch 2, item 11; with boot-arg mali-oom=1 the kernel also answers a pending
tiler OOM there), waits 10 s more, and when the fence still has not signalled sends "cs" once more (did CS_EXTRACT / the command pointer
move between the two dumps: slow, or stuck?). A fence that signals after the dump goes on to the pixel check as MaliMetal wrote it.
The "hakios-diag" lines need boot-arg mali-diag=1 (entry g); without it the kernel only logs them.

    patch_vk_test_v30.py IN/vk_test.c OUT/vk_test.c IN/vk_gfx.c OUT/vk_gfx.c      (IN may be OUT)
"""
import sys

INC_OLD = '#include "usertest.h"\n'
INC_NEW = INC_OLD + '''
/* HakiOS gpu-test patch 3 (scripts/patch_vk_test_v30.py): the diagnostics talk to the kernel through MALI_LOG. */
#include <IOKit/IOKitLib.h>
#include "mali_uapi.h"
'''

HELPERS_OLD = 'int vk_test(void)\n{\n'
HELPERS_NEW = r'''/* ---- HakiOS gpu-test patch 3 (v29, v30 form): what a failed compute result says. */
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

/* HakiOS gpu-test patch 4 (v30): the same line from vk_gfx.c. */
void hakios_mali_diag(const char *what);
void hakios_mali_diag(const char *what)
{
   mali_diag(what);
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

/* v30 (reviewer, v29 review): once a dispatch did not finish, the queue may be stuck: every later dispatch step is skipped. */
static int diag_stuck;

/* The test's dispatch once more (a new command buffer, the descriptor set as it is now) into `target`, filled with 0xdeadbeef first. */
static unsigned diag_dispatch(const struct diag_vk *v, const char *label, volatile uint32_t *target)
{
   if (diag_stuck) {
      say("vk-test: diag [%s]: skipped (an earlier dispatch did not finish)", label);
      return COUNT;
   }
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
   if (r != VK_SUCCESS) {
      diag_stuck = 1;
      say("vk-test: diag [%s]: the dispatch did not finish: the later dispatch steps are skipped", label);
      mali_diag("cs");
      return COUNT;
   }
   return diag_report(label, target);
}

int vk_test(void)
{
'''

CHECK_OLD = '''   say("vk-test: compute result: %u of %u words wrong", bad, COUNT);
'''
CHECK_NEW = CHECK_OLD + r'''   /* HakiOS gpu-test patch 3 (v29, v30 form): find out why, and go on with a setting that works. */
   if (bad) {
      DLOAD(diag_reset_fences, vkResetFences)
      const struct diag_vk dv = {dev, queue, fence, pipeline, pl, ds, &cbai, &cbbi, alloc_cb, begin_cb, cmd_bind_pipe, cmd_bind_ds,
                                 cmd_dispatch, end_cb, diag_reset_fences, queue_submit, wait_fences};
      const unsigned d_first = diag_report("D1 right after the fence", out);
      usleep(200000);
      diag_report("D1 200 ms later", out);
      sys_dcache_flush((void *)(uintptr_t)out, COUNT * 4);
      diag_report("D1 after DC CIVAC over the CPU mapping", out);
      mali_diag("regs");
      mali_diag("flush");
      const unsigned d_flush = diag_report("D3 after the kernel's GPU_CMD clean+invalidate of L2 and LSC", out);
      const unsigned d_again = diag_dispatch(&dv, "D4 same dispatch again, same buffer", out);
      mali_diag("regs");

      /* D5: a second buffer, bound while the kernel maps client buffers GPU-uncached. It is not freed here (the device takes it along). */
      unsigned d_nc = COUNT;
      VkBuffer nc_buffer = VK_NULL_HANDLE;
      VkDeviceMemory nc_memory = VK_NULL_HANDLE;
      volatile uint32_t *nc_out = NULL;
      if (diag_stuck) {
         say("vk-test: diag [D5]: skipped (an earlier dispatch did not finish)");
      } else {
         mali_diag("leaf=2");
         if (create_buffer(dev, &bci, NULL, &nc_buffer) == VK_SUCCESS && alloc_mem(dev, &mai, NULL, &nc_memory) == VK_SUCCESS &&
             bind_buf(dev, nc_buffer, nc_memory, 0) == VK_SUCCESS && map_mem(dev, nc_memory, 0, VK_WHOLE_SIZE, 0, (void **)&nc_out) == VK_SUCCESS) {
            const VkDescriptorBufferInfo nc_dbi = {.buffer = nc_buffer, .offset = 0, .range = VK_WHOLE_SIZE};
            const VkWriteDescriptorSet nc_wds = {.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = ds, .dstBinding = 0, .descriptorCount = 1,
                                                 .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = &nc_dbi};
            update_ds(dev, 1, &nc_wds, 0, NULL);
            d_nc = diag_dispatch(&dv, "D5 new buffer bound GPU-uncached (leaf=2)", nc_out);
            say("vk-test: diag [D5]: the second buffer stays allocated until the device is destroyed");
         } else {
            say("vk-test: diag [D5]: could not make the second buffer");
         }
         mali_diag("leaf=0");   /* always back to the client's own choice before anything else is bound */
      }

      /* D6a (control): the first buffer again after the address spaces were re-programmed with the memattr they already have.
         D6b: the same with Panthor's non-coherent translation (index 1 0x8f, index 3 0x8c). */
      update_ds(dev, 1, &wds, 0, NULL);
      unsigned d_same = COUNT, d_midgard = COUNT;
      if (!diag_stuck) {
         mali_diag("memattr=same");
         d_same = diag_dispatch(&dv, "D6a first buffer, memattr re-programmed unchanged (control)", out);
      }
      if (d_same && !diag_stuck) {
         mali_diag("memattr=4c4c4c4c8c4c8f4c");
         d_midgard = diag_dispatch(&dv, "D6b first buffer, memattr 0x4c4c4c4c8c4c8f4c", out);
      }
      const char *fix = "none";
      if (!d_same) {
         fix = "re-programming the address spaces (same memattr): the value was not the cause";
      } else if (!d_midgard) {
         fix = "memattr 0x4c4c4c4c8c4c8f4c (kept)";
      } else {
         if (!diag_stuck)
            mali_diag("memattr=boot");
         if (!d_nc) {
            mali_diag("leaf=2");
            fix = "GPU-uncached client buffers (leaf=2, kept)";
         }
      }
      say("vk-test: diag verdict: first dispatch %u wrong, after the kernel flush %u, again %u, GPU-uncached %u, memattr same %u, memattr 0x8f/0x8c %u%s -> going on with: %s",
          d_first, d_flush, d_again, d_nc, d_same, d_midgard, diag_stuck ? " (a dispatch did not finish)" : "", fix);
      if (strcmp(fix, "none"))
         bad = 0;
   }
'''

GFX_DECL_OLD = '#include "usertest.h"\n'
GFX_DECL_NEW = GFX_DECL_OLD + '''
/* HakiOS gpu-test patch 4 (scripts/patch_vk_test_v30.py): a "hakios-diag <what>" line to the kernel (vk_test.c, patch 3). */
void hakios_mali_diag(const char *what);
'''

GFX_WAIT_OLD = '''   VkResult r = wait_fences(dev, 1, &fence, VK_TRUE, 20ull * 1000000000ull);
   say("vk-gfx: vkWaitForFences -> %d", (int)r);
   if (r != VK_SUCCESS)
      return 1;
'''
GFX_WAIT_NEW = r'''   VkResult r = wait_fences(dev, 1, &fence, VK_TRUE, 20ull * 1000000000ull);
   say("vk-gfx: vkWaitForFences -> %d", (int)r);
   if (r != VK_SUCCESS) {
      /* HakiOS gpu-test patch 4 (v30): what the command streams are doing, twice, 10 s apart. */
      hakios_mali_diag("cs");
      r = wait_fences(dev, 1, &fence, VK_TRUE, 10ull * 1000000000ull);
      say("vk-gfx: diag: 10 s more after the cs dump: vkWaitForFences -> %d", (int)r);
      if (r != VK_SUCCESS) {
         hakios_mali_diag("cs");
         say("vk-gfx: diag: still not signalled; compare the two cs dumps (did the command pointer / CS extract move?)");
         return 1;
      }
      say("vk-gfx: diag: the fence signalled after the cs dump; the pixel check follows");
   }
'''


def patch(path_in, path_out, pairs, what):
    text = open(path_in).read()
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit(what + ': anchor not found exactly once (MaliMetal moved?): ' + old.strip()[:60])
        text = text.replace(old, new, 1)
    open(path_out, 'w').write(text)


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    t_in, t_out, g_in, g_out = sys.argv[1:5]
    if 'PAN_I_WANT_A_BROKEN_VULKAN_DRIVER' not in open(t_in).read():
        sys.exit('vk_test.c: patch 2 (scripts/patch_vk_test_v11.py) must be applied first')
    if 'hakios-diag' in open(t_in).read() or 'hakios_mali_diag' in open(g_in).read():
        sys.exit('vk_test.c / vk_gfx.c: already patched (patch_vk_test_v29.py or v30)')
    patch(t_in, t_out, ((INC_OLD, INC_NEW), (HELPERS_OLD, HELPERS_NEW), (CHECK_OLD, CHECK_NEW)), 'vk_test.c')
    patch(g_in, g_out, ((GFX_DECL_OLD, GFX_DECL_NEW), (GFX_WAIT_OLD, GFX_WAIT_NEW)), 'vk_gfx.c')
    print('vk_test.c: HakiOS patch 3 applied (v30 form of the compute diagnostics) ->', t_out)
    print('vk_gfx.c: HakiOS patch 4 applied (v30: "hakios-diag cs" on a graphics fence timeout) ->', g_out)


if __name__ == '__main__':
    main()
