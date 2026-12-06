// HakiOS own code (v16b). The pmsg ring (0x480f0000, 0x80000 B) is mapped Device memory (kIOMapInhibitCache): only naturally
// aligned 32-bit volatile loads may touch it (v16 used memcpy/unaligned loads on it -> "Unaligned kernel data abort", ESR
// 0x96000021). ringCopyTimeOrder copies the ring with aligned 32-bit loads into normal memory, in time order; ringFindRunId
// then parses the last "HAKIOS-RUN <12 lowercase hex> " in that copy. No libc string/memory routine is used in this file.
#pragma once
#include <stdint.h>

// read32(ctx, byteOffset): one aligned 32-bit volatile load from the mapping. Ring: u32 sig "DBGC" 0x43474244, u32 start (write
// cursor), u32 size; data from +12, capacity bytes - 12. Returns the number of bytes written to out (cap bytes), 0 if invalid.
typedef uint32_t (*RingRead32) (void *ctx, uint32_t byteOffset);

static inline uint32_t ringCopyTimeOrder (RingRead32 read32, void *ctx, uint32_t bytes, uint8_t *raw, uint8_t *out,
                                          uint32_t *sigOut, uint32_t *startOut, uint32_t *sizeOut)
{
  const uint32_t sig = read32 (ctx, 0), start = read32 (ctx, 4), size = read32 (ctx, 8);
  const uint32_t cap = bytes - 12;
  if (sigOut) *sigOut = sig;
  if (startOut) *startOut = start;
  if (sizeOut) *sizeOut = size;
  if ((bytes & 3) || bytes < 16 || sig != 0x43474244u || start >= cap || size > cap || (size < cap && start != size)) return 0;
  for (uint32_t off = 0; off < cap; off += 4) {               // data begins at +12: still 4-byte aligned
    const uint32_t w = read32 (ctx, 12 + off);
    raw[off] = uint8_t (w); raw[off + 1] = uint8_t (w >> 8); raw[off + 2] = uint8_t (w >> 16); raw[off + 3] = uint8_t (w >> 24);
  }
  if (size < cap) { for (uint32_t i = 0; i < size; i++) out[i] = raw[i]; return size; }
  for (uint32_t i = 0; i < cap; i++) out[i] = raw[(start + i) % cap];
  return cap;
}

static inline bool ringFindRunId (const uint8_t *flat, uint32_t n, char id[13])
{
  static const char tag[] = "HAKIOS-RUN ";
  bool found = false;
  for (uint32_t i = 0; i + 24 <= n; i++) {
    bool ok = true;
    for (unsigned k = 0; k < 11 && ok; k++) ok = flat[i + k] == uint8_t (tag[k]);
    if (!ok) continue;
    for (unsigned k = 0; k < 12 && ok; k++) { const uint8_t c = flat[i + 11 + k]; ok = (c >= 0x30 && c <= 0x39) || (c >= 0x61 && c <= 0x66); }
    ok = ok && flat[i + 23] == 0x20;
    if (!ok) continue;
    for (unsigned k = 0; k < 12; k++) id[k] = char (flat[i + 11 + k]);
    id[12] = 0;
    found = true;                                                // keep the last one in time order
  }
  return found;
}
