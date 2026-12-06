set -e
H=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0
sed -i 's/\r$//' "$H"/*.sh
cp "$H/12-collect.sh" /root/stage0/out/sources/
bash "$H/12-collect.sh" > /root/stage0/logs/12-collect.log 2>&1
grep -n 'serial\|verified' /root/stage0/logs/12-collect.log
bash "$H/13-refresh.sh" | head -1
cd /mnt/c/Users/<user>/Desktop/HakiOS/stage0-out
grep -E 'boot.img|boot-fd619000.img|SILICIUM_UEFI.*fd|tb375fc.dtb|boot.json' SHA256SUMS
ls
python3 -c "import json;r=json.load(open('verify.json'));print('verify all_ok',r['all_ok'],sum(c['ok'] for c in r['checks']),'/',len(r['checks']));print(r['boot_img']['sha256'], r['fd']['sha256'], r['kernel_field'])"
