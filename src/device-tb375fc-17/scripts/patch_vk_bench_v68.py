#!/usr/bin/env python3
# HakiOS v68: vk_bench.c: wake-up latency measurements at the start (usleep, nanosleep, a pthread ping-pong, sched_yield). Usage: in.c out.c
import sys
src = open(sys.argv[1], newline='').read()


def rep(a, b):
    global src
    assert src.count(a) == 1, a[:80]
    src = src.replace(a, b)


rep('#include <time.h>\n', '#include <time.h>\n#include <pthread.h>\n#include <sched.h>\n#include <unistd.h>\n')
rep('   gdev = dev;\n   gqueue = queue;\n   gmem = mem;\n', r"""   gdev = dev;
   gqueue = queue;
   gmem = mem;
   wake_measure();
""")
rep('int vk_bench(PFN_vkGetDeviceProcAddr gdpa,', r"""/* v68: what does a sleeping thread cost? */
static pthread_mutex_t wake_mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake_cond = PTHREAD_COND_INITIALIZER;
static int wake_turn;
static void *wake_pong(void *arg)
{
   (void)arg;
   for (int i = 0; i < 100; i++) {
      pthread_mutex_lock(&wake_mutex);
      while (wake_turn != 1)
         pthread_cond_wait(&wake_cond, &wake_mutex);
      wake_turn = 0;
      pthread_cond_broadcast(&wake_cond);
      pthread_mutex_unlock(&wake_mutex);
   }
   return NULL;
}
static void wake_measure(void)
{
   double t0 = now_ms();
   for (int i = 0; i < 20; i++)
      usleep(100);
   const double u100 = (now_ms() - t0) / 20;
   t0 = now_ms();
   for (int i = 0; i < 20; i++)
      usleep(1000);
   const double u1000 = (now_ms() - t0) / 20;
   t0 = now_ms();
   for (int i = 0; i < 20; i++) {
      struct timespec ts = {0, 100000};
      nanosleep(&ts, NULL);
   }
   const double n100 = (now_ms() - t0) / 20;
   t0 = now_ms();
   for (int i = 0; i < 2000; i++)
      sched_yield();
   const double y = (now_ms() - t0) / 2000;
   pthread_t th;
   double pp = -1;
   if (pthread_create(&th, NULL, wake_pong, NULL) == 0) {
      t0 = now_ms();
      for (int i = 0; i < 100; i++) {
         pthread_mutex_lock(&wake_mutex);
         wake_turn = 1;
         pthread_cond_broadcast(&wake_cond);
         while (wake_turn != 0)
            pthread_cond_wait(&wake_cond, &wake_mutex);
         pthread_mutex_unlock(&wake_mutex);
      }
      pp = (now_ms() - t0) / 100;
      pthread_join(th, NULL);
   }
   say("vk-bench: wake-up: usleep(100) takes %.3f ms, usleep(1000) %.3f ms, nanosleep(100 us) %.3f ms, sched_yield %.4f ms, a pthread ping-pong round trip %.3f ms", u100, u1000, n100, y, pp);
}

int vk_bench(PFN_vkGetDeviceProcAddr gdpa,""")
open(sys.argv[2], 'w', newline='').write(src)
print('vk_bench v68 patch applied')
