X=/root/stage2/xnu-hakios
cd $X; git branch --show-current; git log --oneline -1
grep -n "HAKIOS-UFS" pexpert/arm/pe_init.c | head -20
wc -l pexpert/arm/pe_init.c
