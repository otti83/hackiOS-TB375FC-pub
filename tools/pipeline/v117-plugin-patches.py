#!/usr/bin/env python3
"""HakiOS v117 (own): early scheduling of the render server's render command buffers (boot-arg mesch).

The render server submits a frame's swap once its command buffer is scheduled, and starts the next frame only after the swap retired.
Here "scheduled" comes after the encoding thread replayed the whole command buffer and the runtime submitted it (rep + sub: 12-16 ms on the
heavy home-screen frames, v99 timeline), so a frame whose replay passes about 14 ms misses the next vsync (intervals of 16.7 / 33.3 ms, 45-48
fps). With mesch=1 the scheduled handlers of the render server's own render command buffers run at commit. Order is kept: one encoding thread
replays every command buffer of the process in commit order and mq=1 puts every queue on one Vulkan queue, so the display's GPU copy, committed
after the swap, still runs after the frame; the swap after it still waits for that copy (the display driver's transferred).
mesch=2: on in the odd 4-second windows of uptime only (an A/B in one boot). Default off.

usage: v117-plugin-patches.py plugin|frontend <metal-plugin dir>
"""
import sys
from pathlib import Path


def rep(s, a, b, what):
    assert s.count(a) == 1, (what, s.count(a))
    return s.replace(a, b)


def plugin(d):
    p = d / 'NativeMaliMetalPlugin.mm'
    s = p.read_text()
    if 'NATIVE_METAL_EARLY_SCHED' in s:
        return
    s = rep(s, '''                setenv("NATIVE_METAL_SCHED_WAIT", wait, 1);
        }
''', '''                setenv("NATIVE_METAL_SCHED_WAIT", wait, 1);
        }
        {
            // HakiOS v117: mesch=1, the render server's render command buffers are scheduled at commit (frontend earlySchedNow); =2 alternates 4 s.
            char es[8];
            if (server && bootArgValue("mesch", es, sizeof es))
                setenv("NATIVE_METAL_EARLY_SCHED", es, 1);
        }
''', 'plugin env')
    p.write_text(s)


def frontend(d):
    p = d / 'frontend/NativeBridgeMetalFrontend.mm'
    s = p.read_text()
    if 'earlyScheduled' in s:
        return
    s = rep(s, '@property(nonatomic) BOOL schedulingDeferred;',
            '@property(nonatomic) BOOL earlyScheduled;   // HakiOS v117: its scheduled handlers ran at commit (earlySchedNow)\n'
            '@property(nonatomic) BOOL schedulingDeferred;', 'property')
    s = rep(s, '''static bool schedWaitOn() {return schedWaitMode()!=0;}
''', '''static bool schedWaitOn() {return schedWaitMode()!=0;}
// HakiOS v117 (boot-arg mesch, the render server only): see scripts/v117-plugin-patches.py.
static bool earlySchedNow() {
 static const int mode=[]{const char *v=getenv("NATIVE_METAL_EARLY_SCHED");return v?atoi(v):0;}();
 if(mode==1)return true;
 if(mode==2)return (nowUs()/4000000)%2==1;
 return false;
}
''', 'earlySchedNow')
    s = rep(s, ''' ENCODE([self submit]);
 encodeFlush();
}
''', ''' ENCODE([self submit]);
 encodeFlush();
 if(earlyEligible && encodedWork.passes>0 && !self.encodeFailure && !(schedWaitOn() && schedWaitMode()==2) && earlySchedNow())[self scheduleEarly];
}
// HakiOS v117: the scheduled handlers now, on the committing thread, once (didSchedule then delivers nothing).
- (void)scheduleEarly {
 NSArray *handlers;
 @synchronized(self){
  if(_schedulingDelivered)return;
  _schedulingDelivered=YES;self.earlyScheduled=YES;handlers=[_scheduledHandlers copy];[_scheduledHandlers removeAllObjects];
 }
 static bool told;
 if(!told){told=true;forwardConsole("v117: render server command buffers scheduled at commit (mesch)");}
 for(MTLCommandBufferHandler block in handlers)block((id<MTLCommandBuffer>)self);
 dispatch_group_leave(_schedulingHandlers);
}
''', 'commit')
    s = rep(s, ''' if(schedWaitOn() && (schedWaitMode()==2 || !gCountsSurfaceUse) && !self.failedLocally && _surfaces.count) {
  // finish delivers it, once the GPU is done with the surfaces
  @synchronized(self){self.schedulingDeferred=YES;}
  return;
 }
 NSArray *handlers;
 @synchronized(self){
  _schedulingDelivered=YES;handlers=[_scheduledHandlers copy];[_scheduledHandlers removeAllObjects];
 }''', ''' @synchronized(self){if(self.earlyScheduled)return;}   // v117: delivered at commit
 if(schedWaitOn() && (schedWaitMode()==2 || !gCountsSurfaceUse) && !self.failedLocally && _surfaces.count) {
  // finish delivers it, once the GPU is done with the surfaces
  @synchronized(self){self.schedulingDeferred=YES;}
  return;
 }
 NSArray *handlers;
 @synchronized(self){
  if(_schedulingDelivered)return;   // v117: scheduleEarly won the race
  _schedulingDelivered=YES;handlers=[_scheduledHandlers copy];[_scheduledHandlers removeAllObjects];
 }''', 'didSchedule')
    s = rep(s, ''' if(self.committed && !self.submitted && !_schedulingDelivered)return MTLCommandBufferStatusCommitted;
''', ''' if(self.committed && !self.submitted && !_schedulingDelivered)return MTLCommandBufferStatusCommitted;
 if(self.earlyScheduled && !self.submitted)return MTLCommandBufferStatusScheduled;   // v117
''', 'status')
    s = rep(s, '''- (void)waitUntilScheduled {
 if(!self.committed)return;
''', '''- (void)waitUntilScheduled {
 if(!self.committed || self.earlyScheduled)return;   // v117: delivered at commit
''', 'waitUntilScheduled')
    p.write_text(s)


if __name__ == '__main__':
    {'plugin': plugin, 'frontend': frontend}[sys.argv[1]](Path(sys.argv[2]))
