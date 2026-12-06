#pragma once
#include <IOKit/IOLib.h>
struct IOTimerEventSource:OSObject{ typedef void (*Action)(OSObject*,IOTimerEventSource*); static IOTimerEventSource* timerEventSource(OSObject*,Action); void setTimeoutMS(unsigned);};
