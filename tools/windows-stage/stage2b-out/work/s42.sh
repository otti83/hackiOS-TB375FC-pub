S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
D=/root/stage2b/work-alpha/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/AARCH64/SiliciumPkg/Sec/Sec/DEBUG
sed -i 's/\r$//' $S/fd/sources/56-sec-x19.py
python3 -I $S/fd/sources/56-sec-x19.py $S/SILICIUM_UEFI-2b-alpha.fd $D/Sec.dll.map $D/Sec.efi $S/fd/sec-x19.txt
