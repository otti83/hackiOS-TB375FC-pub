#pragma once
#include <IOKit/IOLib.h>
struct IOService:OSObject{ static IOService* getPlatform(); bool attach(IOService*); void registerService(); };
struct IOPMPowerSource:IOService{ void setPSProperty(const OSSymbol*,OSObject*); void setBatteryInstalled(bool);void setExternalConnected(bool);void setExternalChargeCapable(bool);void setIsCharging(bool);void setAtCriticalLevel(bool);void setCurrentCapacity(unsigned);void setMaxCapacity(unsigned);void setVoltage(unsigned);void setAmperage(int);void setTimeRemaining(int);void setCycleCount(unsigned);void updateStatus();};
struct OSMetaClass{static void* preModLoad(const char*); static bool postModLoad(void*);};
