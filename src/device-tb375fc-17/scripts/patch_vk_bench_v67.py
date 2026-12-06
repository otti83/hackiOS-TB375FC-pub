#!/usr/bin/env python3
# HakiOS v67: vk_bench.c: a spin wait (vkGetFenceStatus without sleeping) next to vkWaitForFences, for command buffers of 1 and 6 passes. Usage: in.c out.c
import sys
src = open(sys.argv[1], newline='').read()


def rep(a, b):
    global src
    assert src.count(a) == 1, a[:80]
    src = src.replace(a, b)


rep('F(MapMemory) F(GetImageSubresourceLayout)', 'F(MapMemory) F(GetImageSubresourceLayout) F(GetFenceStatus)')
rep('L(MapMemory) L(GetImageSubresourceLayout)', 'L(MapMemory) L(GetImageSubresourceLayout) L(GetFenceStatus)')
rep('   say("vk-bench: done");\n   return 0;\n}',
    r"""   /* v67: where do the ~15 ms of a command buffer go? vkWaitForFences against a spin on vkGetFenceStatus (no sleep), 1 and 6 passes at 256x256 */
   {
      W = 256;
      H = 256;
      VkImage wi;
      VkImageView wv;
      if (make_image(VK_IMAGE_TILING_OPTIMAL, color, 0, &wi, &wv, NULL)) {
         const VkRect2D area = {{0, 0}, {W, H}};
         for (unsigned pi = 0; pi < 2; pi++) {
            PASSES = pi ? 6 : 1;
            record(cfg[0].pipe, wv, wv, wi, wi, 1, 0, area, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
            const double waited = run() * PASSES;
            double best = 1e30;
            for (unsigned r = 0; r < 6; r++) {
               vk.ResetFences(gdev, 1, &gfence);
               const VkSubmitInfo si = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &gcmd};
               const double t0 = now_ms();
               if (vk.QueueSubmit(gqueue, 1, &si, gfence) != VK_SUCCESS)
                  break;
               unsigned n = 0;
               while (vk.GetFenceStatus(gdev, gfence) != VK_SUCCESS && now_ms() - t0 < 2000.0)
                  n++;
               const double t = now_ms() - t0;
               if (r && t < best)
                  best = t;
               if (r == 5)
                  say("vk-bench: spin wait, %u pass(es) 256x256: last %7.3f ms (%u polls)", PASSES, t, n);
            }
            say("vk-bench: command buffer of %u pass(es), 256x256: vkWaitForFences %7.3f ms, spin on vkGetFenceStatus %7.3f ms", PASSES, waited, best);
         }
      }
      PASSES = 6;
      W = 1072;
      H = 1904;
   }
   say("vk-bench: done");
   return 0;
}""")
open(sys.argv[2], 'w', newline='').write(src)
print('vk_bench v67 patch applied')
