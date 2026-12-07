# Set up the ESPHome reader

## Wire and flash

1. Plug the four-pin cable into either STEMMA QT connector on Adafruit board 5579 and into the Feather V2 QT connector. Power the Feather via a USB-C **data** cable. The battery is optional.
2. Copy [water-meter.yaml](../esphome/water-meter.yaml) and both files in the accompanying [packages directory](../esphome/packages) into your ESPHome configuration directory, keeping the `packages/` subdirectory. Open the reader in ESPHome Device Builder. It already selects board `adafruit_feather_esp32_v2`, ESP-IDF, and the switched QT supply on GPIO2. It uses SDA 22, SCL 20 and a 100 kHz I²C bus.
3. Put your own `wifi_ssid`, `wifi_password`, `water_meter_api_key` and `water_meter_ota_password` in ESPHome's private secrets file. The native API encryption key is 32 random bytes encoded in Base64. Use Device Builder's generated key or generate one with `openssl rand -base64 32`.
4. For a new Feather select **Install → Plug into this computer**, then select the USB serial port. Once the device joins Wi-Fi, add its ESPHome integration in Home Assistant. Future firmware updates can use **Install → Wirelessly**.
5. Find **Water pulse data**, **Start signal test** and **Signal test result** on the ESPHome device. No MQTT broker is required. The native API reports cumulative counts about every 15 seconds when they change.

The reader exposes **Magnetic sensor problem** as a diagnostic binary sensor. A ten-second observation window without any finite Y-axis sample signals a fault. A steady magnetic field with the water off is healthy. While the fault is active, the pulse source reports unavailable. Counting resumes with the same counter when readings return. Water used while the magnetometer cannot measure pulses needs a mechanical reference to reconcile.

## Verify and calibrate

Press **Start signal test** and draw water for 30 seconds. The result reports Y-axis minimum and maximum in µT and the number of complete crossings with a margin. The reference thresholds in the YAML are **−51.5 and −50.0 µT**. They depend on position, axis and orientation. Three cycles that cross both thresholds with 0.3 µT of additional margin produce “Good signal”.

![Illustrative 30-second tests on the same scale. Still water gives zero test cycles. With flow, the signal reaches −51.8 µT and then −49.7 µT four times.](img/signal-test.svg)

Compare **Signal test result** for two separate runs: one with all taps closed, one during a steady draw. The Feather reports the range and cycle count as text. A “Check flow and sensor position” result with the water off is expected. During the draw, look for at least three complete cycles; the minimum and maximum alone cannot tell you how many cycles occurred.

If the result shows no cycles during a steady draw, compare the minimum and maximum with the thresholds. Try rotating or sliding the sensor slightly. If necessary, choose `low_threshold` and `high_threshold` comfortably inside the observed swing and farther apart than the still-water noise. Flash the change and repeat. Keep the 16 ms sample interval and the installation position fixed during verification.

With water off, the session pulse count should stay still. Record the dial and pulse count, draw a measured quantity quickly, then repeat slowly. Compare pulses per litre for both runs. A substantial difference is a reason to check alignment and missed crossings before trusting the volume conversion. If possible test the fastest outlet that will actually be used.

After final mounting, take a baseline dial reading as described in [Home Assistant setup](home-assistant.md). Repeat after roughly 100 L or more; use the actual difference in the dial readings. Example: 3,200 pulses between 10.0000 and 10.1000 m³ gives 32 pulses/L. A longer reference interval reduces the effect of reading the last digit. Keep the sensor fixed throughout.
