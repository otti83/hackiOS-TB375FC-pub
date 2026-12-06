#pragma once
#include <stdint.h>
#include <stddef.h>
typedef uint64_t vm_offset_t; typedef uint64_t vm_size_t; typedef int kern_return_t;
#define kIOReturnSuccess 0
void IODelay(unsigned); void IOSleep(unsigned); void IOLog(const char*, ...);
#define OSSafeReleaseNULL(x) do{ if(x){(x)->release();(x)=nullptr;} }while(0)
#define OSTypeAlloc(T) (new T)
struct OSObject { virtual ~OSObject(){} void release() const {} virtual bool init(){return true;} };
#define OSDeclareDefaultStructors(x)
#define OSDefineMetaClassAndStructors(a,b)
template<class T> T* OSDynamicCast_(OSObject*o){return (T*)o;}
#define OSDynamicCast(T,o) ((T*)(o))
struct OSSymbol:OSObject{static OSSymbol* withCString(const char*);};
struct OSNumber:OSObject{static OSNumber* withNumber(unsigned long long,int);};
struct OSBoolean:OSObject{}; extern OSBoolean *kOSBooleanTrue,*kOSBooleanFalse;
struct OSDictionary:OSObject{static OSDictionary* withCapacity(int); bool setObject(const void*,OSObject*);};
uint64_t mach_absolute_time(); void absolutetime_to_nanoseconds(uint64_t,uint64_t*); 
#define NSEC_PER_SEC 1000000000ull
