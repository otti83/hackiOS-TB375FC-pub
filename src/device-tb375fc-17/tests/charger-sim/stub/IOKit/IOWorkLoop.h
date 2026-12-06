#pragma once
#include <IOKit/IOTimerEventSource.h>
struct IOWorkLoop:OSObject{ static IOWorkLoop* workLoop(); int addEventSource(IOTimerEventSource*);};
