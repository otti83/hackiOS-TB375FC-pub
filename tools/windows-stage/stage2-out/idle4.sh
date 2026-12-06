W=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/.cache/xnu-work
sed -n 555,600p $W/osfmk/kern/machine.c
echo ==== cpu_common 580-615
sed -n 580,615p $W/osfmk/arm/cpu_common.c
echo ==== AppleARMSMP 230-330
sed -n 230,330p $W/iokit/Kernel/arm/AppleARMSMP.cpp
grep -n "cpus\b\|\"cpus\"\|ml_get_max_cpus\|topology" $W/iokit/Kernel/arm/AppleARMSMP.cpp | head -20
