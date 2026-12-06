O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
ls $O
echo == tree; ls $O/tree | head -50
echo == refer; ls $O/tree/refer
echo == build; ls $O/tree/build | head -40
echo == drivers; ls $O/tree/drivers
echo == armcpu; grep -rn "armcpu_spi_attach" $O/tree/drivers/ArmCpu/*.h 2>/dev/null | head -3
nm $O/kernel/kernel.macho 2>/dev/null | grep -i "armcpu_spi_attach\|armcpu_spi_mask" | head
