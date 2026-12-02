# Soil Moisture Calibration

1. Upload `hardware/arduino/soil_moisture/soil_moisture.ino`.
2. Open Serial Monitor at 9600 baud.
3. Measure the raw value in dry soil.
4. Measure the raw value in well-watered soil.
5. Put the measured values into `dryValue` and `wetValue`.
6. Run repeated tests before selecting final thresholds.

The 850 / 350 values included in the example are placeholders and must be verified with the actual sensor.
