/* host check of loader/lzma/LzmaDec.c on the real payload's stream: status, consumed bytes, time */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "lzma/LzmaDec.c"
static void *a_alloc(ISzAllocPtr p, size_t n) { (void)p; return malloc(n); }
static void a_free(ISzAllocPtr p, void *q) { (void)p; free(q); }
int main(int argc, char **argv)
{
	FILE *f = fopen(argv[1], "rb"); fseek(f, 0, SEEK_END); long n = ftell(f); rewind(f);
	unsigned char *src = malloc(n); fread(src, 1, n, f); fclose(f);
	SizeT outn = strtoull(argv[2], 0, 0), dl = outn, sl = n - 13;
	unsigned char *out = malloc(outn);
	ISzAlloc al = { a_alloc, a_free };
	ELzmaStatus st;
	struct timespec t0, t1; clock_gettime(CLOCK_MONOTONIC, &t0);
	SRes r = LzmaDecode(out, &dl, src + 13, &sl, src, 5, LZMA_FINISH_END, &st, &al);
	clock_gettime(CLOCK_MONOTONIC, &t1);
	printf("res %d status %d out %zu/%zu in %zu/%ld, %.0f ms; props %#x, probs %u\n", r, (int)st, (size_t)dl, (size_t)outn,
	       (size_t)sl, n - 13, (t1.tv_sec - t0.tv_sec) * 1e3 + (t1.tv_nsec - t0.tv_nsec) / 1e6, src[0],
	       (unsigned)(1984 + (0x300u << (src[0] % 9 + (src[0] / 9) % 5))));
	if (argc > 3) { FILE *o = fopen(argv[3], "wb"); fwrite(out, 1, dl, o); fclose(o); }
	return r;
}
