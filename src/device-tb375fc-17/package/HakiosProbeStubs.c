// HakiOS v114b: the one-shot probes Mt6897WifiFw.cpp (hcs 0x1000) and Mt6897BtProbe.cpp (hcs 0x2000) are no longer linked: the
// persistent drivers (Mt6897WifiDrv.cpp, Mt6897BtDrv.cpp; hwlan) replaced them, and the inflated kernel field (LK's limit
// 54,231,360 B) had no room left for v114. These stubs refuse, so an hcs mask with those bits only logs FAILED.
#include <stdbool.h>
bool mt6897_wifi_fw_start(void) {return false;}
bool mt6897_bt_start(unsigned radios) {(void)radios; return false;}
