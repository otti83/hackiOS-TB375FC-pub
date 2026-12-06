# Results of v80 / v80b (2026-12-03 13:57 to 14:09, m8g, 300 s, STOP → back to Android via PSCI)
- **Battery (v80, hakios-battery-gauge=1): it worked.**
  - `MM8013 gauge live (4379 mV, SOC 99 %, flags 0x1, -976 mA)`. The I2C mux gate was open (CLK_CFG_8 is 02020202).
- **Brightness (v80, read only): it could be read.**
  - disp_pwm0 has EN=1 and CON1 is 07990fff (period 4095, level 1945). It matches the buntOS record.
- Brightness (v80b, =2, level 1000): it got as far as publishing the service.
  - The readback of the written value and the request from iPadOS were not logged, so we could not confirm whether the screen dimmed.
  - In v81, add logging of the readback and the request.
- In both, the kernel was healthy and stopped with STOP at 300 s.
