# Result of v64p run 1 (2026-12-03 04:02, 300 s, STOP → back to Android via PSCI)
- Image: v64 plus a reproduction of home screen page swiping.
  - v64 has two changes: a cache that reuses large BOs, and limiting copy updates to once per 8 ms.
  - Reproduction settings: htsyn=150, htpg=20, hfb=25. hwdump was removed.
  - The payload sha is `0a4cd614…`. It was built with stage2-out/payload-v64p/mk-v64p.sh and 156-candidate-v64p.sh.
- Freeze: none (K-freeze 0 times). Screen: the 210 s home screen is correct.
- Frame interval during page swipes (160 to 189 s):

  | Version | p25 | Median | p90 |
  |---|---|---|---|
  | v61b | 35.6 ms | 37.3 ms | 80.5 ms |
  | v64p | 33.3 ms | 34.4 ms | 79.9 ms |

  Only slightly faster.
- Submit breakdown: groupSubmit was 37,388 calls totaling 90 ms (about 2.4 µs each). Copy updates were 1,158 calls totaling 642 ms (36,204 were thinned out).
  - The cost of submit is no longer the main cause.
- BO cache: 131 hits, 218 MiB held. Even so, the p90 spikes (60 to 147 ms after a swipe) remained.
- Next: look for the cause of the remaining spikes (VM_BIND, GPU time of the blur, other waits).
