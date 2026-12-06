I=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/build/storage-abi/include/IOKit/storage
sed -n 395,470p $I/IOStorage.h | grep -v "^\s*\*\|^\s*/\*" 
grep -n "virtual IOReturn read\|IOReturn read(\|    IOReturn read\|virtual void read" $I/IOStorage.h
