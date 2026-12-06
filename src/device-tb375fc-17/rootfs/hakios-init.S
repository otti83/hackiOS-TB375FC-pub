// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS stage 2: /sbin/launchd of the mockfs RAM-disk root (rd=md0). A static Darwin arm64
// process, own code only (no Apple userspace bytes). It opens /dev/console, prints one banner
// and then a heartbeat every 10 s, so the verbose framebuffer console shows that EL0, system
// calls, the scheduler and the timer work. It never exits (pid 1 must not exit).
//
// Darwin arm64 system calls: number in x16, svc #0x80, carry set on error.
//   4 write   5 open   93 select   111 sigsuspend
.text
.globl _start
.p2align 2
_start:
  adrp x0, Lpath@PAGE
  add  x0, x0, Lpath@PAGEOFF
  movz x1, #0x2                 // O_RDWR
  movk x1, #0x2, lsl #16        // | O_NOCTTY (0x20000)
  mov  x2, #0
  mov  x16, #5                  // open("/dev/console", O_RDWR | O_NOCTTY)
  svc  #0x80
  b.cs Lidle
  mov  x19, x0
  adrp x1, Lbanner@PAGE
  add  x1, x1, Lbanner@PAGEOFF
  bl   Lputs                    // write(console, banner)
Lbeat:
  mov  x0, #0
  mov  x1, #0
  mov  x2, #0
  mov  x3, #0
  adrp x4, Ltimeout@PAGE
  add  x4, x4, Ltimeout@PAGEOFF
  mov  x16, #93                 // select(0, NULL, NULL, NULL, {10, 0}): sleep 10 s
  svc  #0x80
  adrp x1, Lbeat_text@PAGE
  add  x1, x1, Lbeat_text@PAGEOFF
  bl   Lputs                    // write(console, heartbeat)
  b    Lbeat
Lidle:
  mov  x0, #0
  mov  x16, #111                // sigsuspend(0): block forever without a console
  svc  #0x80
  b    Lidle

// Lputs: write(x19, x1, strlen(x1)); clobbers x0, x2, x9, x16
Lputs:
  mov  x2, #0
Lstrlen:
  ldrb w9, [x1, x2]
  cbz  w9, Lwrite
  add  x2, x2, #1
  b    Lstrlen
Lwrite:
  mov  x0, x19
  mov  x16, #4
  svc  #0x80
  ret

.data
.p2align 3
Ltimeout:
  .quad 10                      // struct timeval: tv_sec
  .long 0                       //                 tv_usec
  .long 0
Lpath:
  .asciz "/dev/console"
Lbanner:
  .asciz "\nHAKIOS-INIT: /sbin/launchd (pid 1) is running from the mockfs RAM-disk root (md0) on TB375FC\n"
Lbeat_text:
  .asciz "HAKIOS-INIT: heartbeat (every 10 s)\n"
