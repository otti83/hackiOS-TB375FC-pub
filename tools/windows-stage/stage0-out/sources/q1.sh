cd /root/stage0/src/Mu-Silicium
cat Resources/MuPatches/Timer.patch
d=$(dirname "$(grep -rl MT6789Pkg Platforms --include=*.dsc | head -1)")
echo "== $d"; ls "$d"; cat "$d/DeviceBuild.py"
echo "== SiliciumPkg location"; find . -maxdepth 3 -name SiliciumPkg -o -maxdepth 3 -name SiliciumNullPkg
