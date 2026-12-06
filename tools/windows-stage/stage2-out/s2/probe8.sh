I=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/build/storage-abi/include/IOKit/storage
ls $I | head -30
grep -n "getSize\|isWritable\|getContent\b\|getContent (\|getContent(" $I/IOMedia.h | head
grep -n " open\b\|open(\|IOReturn read\|void read\| read(" $I/IOStorage.h | head
grep -n "OSDefineMetaClassAndAbstractStructors\|#include" /root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/refer/IOStorageFamily/IOBlockStorageDevice.cpp | head
cat /root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/build/storage-abi/headers.json | head -20
