#!/usr/bin/env python3
# HakiOS v66: vk_bench.c sweep (PASSES 1 / 6 / 12 at 256x256 and 1072x1904) and three blend equations. Usage: patch_vk_bench_v66.py in.c out.c
import sys
src = open(sys.argv[1], newline='').read()


def rep(a, b):
    global src
    assert src.count(a) == 1, a[:80]
    src = src.replace(a, b)


rep('#define W 1072u\n#define H 1904u\n#define PASSES 6u\n', 'static unsigned W = 1072u, H = 1904u, PASSES = 6u;   /* v66: the sweep changes them */\nstatic unsigned blend_mode;   /* v66: 0 source-over, 1 additive, 2 premultiplied */\n')
rep('{.blendEnable = blend, .srcColorBlendFactor = VK_BLEND_FACTOR_SRC_ALPHA, .dstColorBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,\n       .colorBlendOp = VK_BLEND_OP_ADD, .srcAlphaBlendFactor = VK_BLEND_FACTOR_ONE, .dstAlphaBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,',
    '{.blendEnable = blend,\n       .srcColorBlendFactor = blend_mode == 0 ? VK_BLEND_FACTOR_SRC_ALPHA : VK_BLEND_FACTOR_ONE,\n       .dstColorBlendFactor = blend_mode == 1 ? VK_BLEND_FACTOR_ONE : VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,\n       .colorBlendOp = VK_BLEND_OP_ADD, .srcAlphaBlendFactor = VK_BLEND_FACTOR_ONE, .dstAlphaBlendFactor = blend_mode == 1 ? VK_BLEND_FACTOR_ONE : VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,')
rep('   say("vk-bench: done");\n   return 0;\n}',
    r"""   /* v66: where does the floor come from? ms per command buffer and per pass for PASSES 1 / 6 / 12 at a small and a full-size target */
   {
      static const unsigned sizes[2][2] = {{256, 256}, {1072, 1904}};
      static const unsigned passes[3] = {1, 6, 12};
      for (unsigned sz = 0; sz < 2; sz++) {
         W = sizes[sz][0];
         H = sizes[sz][1];
         VkImage si;
         VkImageView sv;
         if (!make_image(VK_IMAGE_TILING_OPTIMAL, color, 0, &si, &sv, NULL)) {
            say("vk-bench: sweep %ux%u: no image", W, H);
            continue;
         }
         const VkRect2D area = {{0, 0}, {W, H}};
         for (unsigned pi = 0; pi < 3; pi++) {
            PASSES = passes[pi];
            record(cfg[0].pipe, sv, sv, si, si, 1, 0, area, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
            const double floor_ms = run();
            record(cfg[0].pipe, sv, sv, si, si, 1, 8, area, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
            const double fill8 = run();
            record(cfg[2].pipe, sv, sv, si, si, 1, 1, area, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
            const double blend1 = run();
            record(cfg[2].pipe, sv, sv, si, si, 1, 8, area, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
            const double blend8 = run();
            say("vk-bench: sweep %4ux%-4u passes %2u: ms per pass: floor %6.3f (%7.3f per command buffer), 8 constant fills %6.3f, 1 blend fill %6.3f, 8 blend fills %6.3f (%6.4f ms per blend fill)",
                W, H, PASSES, floor_ms, floor_ms * PASSES, fill8, blend1, blend8, (blend8 - floor_ms) / 8);
         }
      }
      PASSES = 6;
      W = 1072;
      H = 1904;
   }
   /* v66: the blend unit or a blend shader? three equations, one fill and eight fills of the full target */
   {
      static const char *names[3] = {"source-over (SRC_ALPHA, ONE_MINUS_SRC_ALPHA)", "additive (ONE, ONE)", "premultiplied (ONE, ONE_MINUS_SRC_ALPHA)"};
      for (unsigned m = 0; m < 3; m++) {
         blend_mode = m;
         VkPipeline bp = make_pipe(vs, fb, 1, 0xf, 0xf, true);
         if (!bp) {
            say("vk-bench: blend %s: no pipeline", names[m]);
            continue;
         }
         record(bp, view0, view1, img0, img1, 1, 1, full, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
         const double b1 = run();
         record(bp, view0, view1, img0, img1, 1, 8, full, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
         const double b8 = run();
         say("vk-bench: blend %-48s: 1 fill %6.3f ms, 8 fills %6.3f ms per pass (%6.4f ms per fill, %4.2f Gpx/s)", names[m], b1, b8, (b8 - b1) / 7,
             W * (double)H * 7 / ((b8 - b1) * 1e6));
      }
      blend_mode = 0;
   }
   say("vk-bench: done");
   return 0;
}""")
open(sys.argv[2], 'w', newline='').write(src)
print('vk_bench v66 patch applied')
