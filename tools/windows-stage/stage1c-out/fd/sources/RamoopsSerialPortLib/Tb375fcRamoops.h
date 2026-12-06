/** @file
  TB375FC ramoops PMSG zone used as the UEFI log ring (HakiOS stage 1c).

  Must match: Linux ramoops on the stock kernel (pmsg zone), our loader
  (loader/mtkdbg.h struct ramoops_hdr, loader/pmsgreq.h) and
  MT6897Pkg/Library/PlatformSecLib/AArch64/PlatformHelper.S (assembly copy of these
  numbers for the first-instruction marker).

  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#ifndef TB375FC_RAMOOPS_H_
#define TB375FC_RAMOOPS_H_

#define TB375FC_RAMOOPS_PMSG_BASE   0x480F0000ULL
#define TB375FC_RAMOOPS_PMSG_SIZE   0x00080000ULL
#define TB375FC_RAMOOPS_SIG         0x43474244U          // "DBGC", PERSISTENT_RAM_SIG
#define TB375FC_RAMOOPS_BANNER_TAG  "[HAKIOS-UEFI] boot #"

#endif
