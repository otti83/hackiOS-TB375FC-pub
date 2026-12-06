#!/usr/bin/env python3
# HakiOS v69: vk_bench.c: a sampling profiler for vkQueueSubmit / vkWaitForFences. Usage: in.c out.c
import sys
src = open(sys.argv[1], newline='').read()


def rep(a, b):
    global src
    assert src.count(a) == 1, a[:80]
    src = src.replace(a, b)


rep('#include <pthread.h>\n', '#include <pthread.h>\n#include <dlfcn.h>\n#include <mach/mach.h>\n#include <mach/mach_time.h>\n')
rep('int vk_bench(PFN_vkGetDeviceProcAddr gdpa,', r"""/* v69: the sampling profiler */
#define PROF_MAX 600
#define PROF_DEPTH 6
static struct prof_sample {
   uint64_t addr[PROF_DEPTH];
   double t_ms;
   int phase;
} prof_samples[PROF_MAX];
static volatile unsigned prof_n;
static volatile int prof_run, prof_phase;
static mach_port_t prof_target;
static double prof_t0;
static void *prof_thread(void *arg)
{
   (void)arg;
   while (prof_run) {
      arm_thread_state64_t st;
      mach_msg_type_number_t cnt = ARM_THREAD_STATE64_COUNT;
      if (prof_phase && prof_n < PROF_MAX && thread_get_state(prof_target, ARM_THREAD_STATE64, (thread_state_t)&st, &cnt) == KERN_SUCCESS) {
         struct prof_sample *s = &prof_samples[prof_n];
         s->phase = prof_phase;
         s->t_ms = now_ms() - prof_t0;
         s->addr[0] = (uint64_t)arm_thread_state64_get_pc(st);
         s->addr[1] = (uint64_t)arm_thread_state64_get_lr(st);
         uint64_t *fp = (uint64_t *)arm_thread_state64_get_fp(st);
         for (unsigned d = 2; d < PROF_DEPTH; d++) {
            s->addr[d] = 0;
            if (!fp || ((uintptr_t)fp & 7) || (uintptr_t)fp < 0x100000000ull)
               continue;
            s->addr[d] = fp[1] & 0x0000007fffffffffull;
            fp = (uint64_t *)(fp[0] & 0x0000007fffffffffull);
         }
         prof_n = prof_n + 1;
      }
      usleep(120);
   }
   return NULL;
}
static void prof_name(uint64_t a, char *out, size_t n)
{
   Dl_info di;
   if (!a) {
      out[0] = 0;
      return;
   }
   if (dladdr((void *)a, &di) && di.dli_fname) {
      const char *base = strrchr(di.dli_fname, '/');
      base = base ? base + 1 : di.dli_fname;
      snprintf(out, n, "%s+%#llx%s%s", base, (unsigned long long)(a - (uint64_t)di.dli_fbase), di.dli_sname ? " " : "", di.dli_sname ? di.dli_sname : "");
   } else {
      snprintf(out, n, "%#llx", (unsigned long long)a);
   }
}
static void prof_report(const char *what, double t_submit, double t_wait)
{
   say("vk-prof: %s: vkQueueSubmit %.3f ms, then the wait / poll %.3f ms; %u samples", what, t_submit, t_wait, prof_n);
   /* unique stacks per phase */
   static char key[PROF_MAX][512];
   static unsigned count[PROF_MAX];
   static int phase_of[PROF_MAX];
   static double first_t[PROF_MAX];
   unsigned uniq = 0;
   for (unsigned i = 0; i < prof_n; i++) {
      char line[512] = "", part[160];
      for (unsigned d = 0; d < PROF_DEPTH; d++) {
         prof_name(prof_samples[i].addr[d], part, sizeof part);
         if (!part[0])
            break;
         if (d)
            strncat(line, " < ", sizeof line - strlen(line) - 1);
         strncat(line, part, sizeof line - strlen(line) - 1);
      }
      unsigned u = 0;
      for (; u < uniq; u++)
         if (phase_of[u] == prof_samples[i].phase && !strcmp(key[u], line))
            break;
      if (u == uniq && uniq < PROF_MAX) {
         strncpy(key[u], line, 511);
         key[u][511] = 0;
         phase_of[u] = prof_samples[i].phase;
         count[u] = 0;
         first_t[u] = prof_samples[i].t_ms;
         uniq++;
      }
      if (u < uniq)
         count[u]++;
   }
   for (unsigned rank = 0; rank < 14; rank++) {
      unsigned best = PROF_MAX;
      for (unsigned u = 0; u < uniq; u++)
         if (count[u] && (best == PROF_MAX || count[u] > count[best]))
            best = u;
      if (best == PROF_MAX)
         break;
      say("vk-prof:   phase %d x%u (first at %.2f ms): %.230s", phase_of[best], count[best], first_t[best], key[best]);
      count[best] = 0;
   }
}
static void prof_run_case(unsigned passes, const char *what, VkPipeline pipe, VkImageView view, VkImage image, VkRect2D area)
{
   PASSES = passes;
   record(pipe, view, view, image, image, 1, 0, area, VK_ATTACHMENT_LOAD_OP_LOAD, VK_ATTACHMENT_STORE_OP_STORE);
   prof_target = mach_thread_self();
   for (unsigned mode = 0; mode < 2; mode++) {   /* 0: vkWaitForFences, 1: spin on vkGetFenceStatus */
      for (unsigned r = 0; r < 3; r++) {
         vk.ResetFences(gdev, 1, &gfence);
         const VkSubmitInfo si = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &gcmd};
         prof_n = 0;
         prof_run = 1;
         pthread_t th;
         pthread_create(&th, NULL, prof_thread, NULL);
         usleep(2000);
         prof_t0 = now_ms();
         prof_phase = 1;
         vk.QueueSubmit(gqueue, 1, &si, gfence);
         const double t1 = now_ms();
         prof_phase = 2;
         if (mode == 0)
            vk.WaitForFences(gdev, 1, &gfence, VK_TRUE, 20ull * 1000000000ull);
         else
            while (vk.GetFenceStatus(gdev, gfence) != VK_SUCCESS && now_ms() - prof_t0 < 2000.0) {
            }
         const double t2 = now_ms();
         prof_phase = 0;
         prof_run = 0;
         pthread_join(th, NULL);
         if (r == 2) {
            char title[160];
            snprintf(title, sizeof title, "%s, %s", what, mode ? "spin on vkGetFenceStatus" : "vkWaitForFences");
            prof_report(title, t1 - prof_t0, t2 - t1);
         }
      }
   }
}

int vk_bench(PFN_vkGetDeviceProcAddr gdpa,""")
rep('   say("vk-bench: done");\n   return 0;\n}',
    r"""   /* v69: the profile of one 256x256 command buffer of 1 pass: vkQueueSubmit and the wait */
   {
      W = 256;
      H = 256;
      VkImage pi;
      VkImageView pv;
      if (make_image(VK_IMAGE_TILING_OPTIMAL, color, 0, &pi, &pv, NULL)) {
         const VkRect2D area = {{0, 0}, {W, H}};
         prof_run_case(1, "1 pass 256x256", cfg[0].pipe, pv, pi, area);
      }
      PASSES = 6;
      W = 1072;
      H = 1904;
   }
   say("vk-bench: done");
   return 0;
}""")
open(sys.argv[2], 'w', newline='').write(src)
print('vk_bench v69 patch applied')
