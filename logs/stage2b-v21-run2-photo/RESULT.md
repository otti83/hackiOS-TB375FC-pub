# v21 run 2, user watching (2026-12-01 08:39)

**MILESTONE: the iPadOS 17.7.11 lock screen is on the TB375FC screen** (the user's report).
- Apple logo first, with the wrong aspect ratio (boot logo stretched to 2944x1840).
- Then the lock screen: clock, a red battery icon, and the home-indicator line at the bottom.
- **Touch does not work.** There is no touch driver yet.
- **The wallpaper blinks:** it appears and disappears. This matches 27 poster-extension exits in the ring (CollectionsPoster, AegirPoster, UnityPosterExtension: rv=0x9 reason=7/0x3). SpringBoard keeps relaunching the poster, which then dies. The likely reason is no GPU/Metal.
- SpringBoard and backboardd stay up. Back to Android via STOP/PSCI at about 600 s.
