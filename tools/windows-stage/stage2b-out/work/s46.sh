cd /tmp
python3 -c "
d=open('/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd','rb').read()[:0x10000]
g=bytes.fromhex('e682eeda9080724ebfb978c13cd4e359'); i=d.find(g); print('guid at', [hex(j) for j in range(len(d)) if d.startswith(g,j)]); print(d[0xb7c0:0xb7d0].hex())"
grep -n "x23" se.txt | head
