DEL="hfb=8" ADD=" hfb=1" bash /mnt/<workdir>/setm8g.sh /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v123
grep -A3 'id = "m8g"' /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v123/unixnu.toml | grep -o 'cpus=8\|htsyn=150\|htpg=20\|hfb=1\|hakios-stop-after=300\|hbd=12\|hsa=1'
