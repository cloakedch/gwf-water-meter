# Parts for one reader

These links lead to DigiKey Switzerland. Enter the DigiKey part numbers and quantities using the [CSV](../hardware/digikey.csv) in myLists / BOM Manager. Inventory, prices, VAT and pack sizes depend on the selected region. Reuse a suitable USB supply, data cable and ties if you have them.

| Qty | Item | Order reference | Fit or purpose |
| ---: | --- | --- | --- |
| 1 | Adafruit ESP32 Feather V2, no soldered headers | [1528-5400-ND](https://www.digikey.ch/en/products/detail/adafruit-industries-llc/5400/16129667) | USB-C, STEMMA QT and a single-cell battery input. |
| 1 | Adafruit MMC5603 breakout | [1528-5579-ND](https://www.digikey.ch/en/products/detail/adafruit-industries-llc/5579/16680578) | The sensor base fits Adafruit board 5579. |
| 1 | Adafruit 200 mm STEMMA QT / Qwiic cable | [1528-4401-ND](https://www.digikey.ch/en/products/detail/adafruit-industries-llc/4401/10824265) | Four-pin JST-SH at both ends. Either socket on the sensor works. |
| 1 | Cut-to-length hook-and-loop roll, Panduit HLM-15R0 | [298-12288-ND](https://www.digikey.ch/en/products/detail/panduit-corp/HLM-15R0/317561) | 8.4 mm wide, a narrower alternative to the 12.7 mm design strap. Pass one layer through each 14.1 × 2.9 mm slot. Cut after wrapping the housings and allowing for overlap. |
| 1 | 2.5 mm miniature nylon tie, Panduit PLT1M-M | [298-1021-ND](https://www.digikey.ch/en/products/detail/panduit-corp/PLT1M-M/280034) | Holds the Feather on its tray. |
| 1 | USB-A to USB-C data cable, 0.91 m | [TL784-ND](https://www.digikey.ch/en/products/detail/eaton-tripp-lite/U038-003/5359328) | Used for initial flashing and 5 V power. Fit the plug before closing the enclosure. |

You also need PETG filament, a 3D printer, a 5 V USB supply and a 2.4 GHz Wi-Fi network. Measure the cable route to the nearest outlet before ordering.

**Optional backup battery.** The tray was designed around the [AccuSwiss 25487](https://www.accuswiss.ch/en/Akku-902030-092030-3.7V-500mAh-Li-Polymer-JST-PH-2.00mm-Stecker/25487), a protected 3.7 V, 500 mAh 902030 pouch cell, approximately 30 × 20 × 9 mm, with a two-pin JST-PH plug. This part is sold separately from the DigiKey list. Confirm polarity against the [Feather V2 power guide](https://learn.adafruit.com/adafruit-esp32-feather-v2/power-management-2) before connecting any cell. Leave the pouch and leads free of pressure. USB-only operation works.
