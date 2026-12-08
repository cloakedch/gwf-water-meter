# Print and mount the enclosures

![Register, reading head and sensor mounting position](img/mounting.svg)

## Check the meter before printing

Measure the circular plastic register away from the projecting reading head. The reference register is 72 mm in diameter and has a 15 mm exposed sidewall. The brass body extends about 7 mm beyond it.

A smartphone with a built-in magnetometer is enough for this first check. Open a magnetometer app that plots the **X, Y and Z** magnetic field over time in µT, such as [phyphox’s Magnetic field experiment](https://phyphox.org/experiment/magnetic-field/). Remove any magnetic case or attached wallet before testing.

![Top and side views of a phone held beside the plastic register, with its magnetometer at ring height. An example trace is quiet with the tap closed, cycles slowly and then faster as flow increases, and settles when the tap closes.](img/phone-meter-test.svg)

1. **Find a spot.** Run a tap slowly. Hold the back of the phone close to the curved side of the plastic ring, with the screen facing out. The magnetometer’s location varies by phone. Try different parts of the phone against the same spot, then try another spot around the ring. Pause after each move and look for several repeating swings on at least one axis. Moving or tilting the phone also changes the reading.
2. **Test with the phone still.** Keep the best position and orientation fixed for one recording. Have someone close the tap, open it to a steady trickle, increase the flow, then close it again. Check that the dial stops when the tap is closed. Watch the axis with the clearest swings. It should settle at rest, repeat during the trickle, cycle faster at higher flow and settle again when the dial stops.
3. **Mark the spot on the ring** if you can reproduce that pattern. Leave the dial readable and the utility reading head and lid free to move. If no axis shows a clear pattern, repeat with another phone position or check with the MMC5603 before printing. Use the [reader’s own signal test](setup.md#verify-and-calibrate) to set its thresholds after mounting.

## Print list

| Print one each | Purpose and orientation |
| --- | --- |
| [Sensor base](../hardware/stl/sensor_base.stl) **or** [2 mm offset base](../hardware/stl/sensor_base_2mm.stl) | Stand on the brass-support edge. The alternative moves the shell 2 mm farther out if the meter lid overhangs. Check signal strength again with the offset. |
| [Sensor lid](../hardware/stl/sensor_lid.stl) | Flat outer face on the bed. Two end tabs. |
| [Feather base](../hardware/stl/feather_base.stl) | Stand on the closed end. The print is 90 mm high. Use a 5–8 mm brim. |
| [Feather tray](../hardware/stl/feather_tray.stl) and [lid](../hardware/stl/feather_lid.stl) | Print the tray flat and the lid on its outer face. The lid has four side tabs. |

All STLs are in millimetres and already oriented. Start at 100% scale with PETG, a 0.4 mm nozzle, 0.20 mm layers and three walls. In the slicer, check supports under the strap guides, projecting walls and board supports. Clear support material from the blind latch pockets. Try each lid on its empty base first. For a different strap or printer tolerance, adjust the [OpenSCAD source](../hardware/enclosures.scad), select a part and render it before export. Both sensor bases and the full assembly accept straps 8–12.8 mm wide. The Feather base accepts 8–25 mm with the default strap position. The supplied STLs use 12.7 mm.

## Sensor

![Top views with the lids removed, showing the sensor locating pins, cable exit and orientation of the Feather on the tray.](img/enclosure-interiors.svg)

<a href="img/strap-and-cable.jpg"><img src="img/strap-and-cable.jpg" width="420" alt="Oblique view of the narrow sensor case, the strap threaded through its white guides, and the black-sleeved cable leading to the larger Feather case."></a>

The cable leaves the end of the sensor housing and follows the strap to the Feather. The blue lid is clear to swing open for a manual reading. *Photo by cloakedch, [CC BY 4.0](../LICENSES/CC-BY-4.0.txt).*

1. Hold the sensor base against the marked part of the grey ring. Its concave back follows the plastic. Rest the chamfered lower edge on the brass shoulder. The 39 mm long edge runs horizontally around the ring; the small cable exit faces up.
2. Open and close the meter lid. The sensor shell rises about 8.6 mm above the reference ring. Try the alternative base or another location if the lid touches it.
3. Plug the 200 mm cable into either socket on the MMC5603. Set the PCB onto its supports with the components facing the removable lid. Two diagonal pins locate the board. Route the wires through the exit, leaving the connector inside.
4. Line up the lid relief with the cable outlet. Press gently over each latch until it engages. Feed one layer of strap through the first guide, across the lid and through the opposite guide. Close the overlap outside the guides. A 72 mm circle alone is about 226 mm around; measure the actual route with the housings in place before cutting.
5. Check the utility reading head again. Secure the cable with enough slack to remove the sensor. The enclosure is intended for a dry indoor location.

## Feather and optional battery

Place the optional 30 × 20 × 9 mm pouch cell in the 33 × 23 mm pocket. Route its lead through the gap and tray cut-out. Lay the Feather component-side up on the tray, USB-C toward the cable outlet. Thread a small nylon tie through one pair of tray slots clear of the switches and components. Keep the tie head off the battery.

Seat the tray on its supports. Connect the STEMMA QT lead and USB cable with the lid open. The wires share a 12.6 × 7.7 mm outlet; the plug bodies stay inside. Align the lid and press over the four latches. At the back of the reference ring the case projects about 36.3 mm towards the wall before adding the strap or cable bend. If space is tight, attach the Feather elsewhere within cable reach.

![Actual CAD geometry with four Feather tabs, two sensor tabs and a section through the latch](img/snap-lids.png)

To open either enclosure, remove the strap, pull one tab gently outwards and lift that end of the lid. Then release the other end. After final mounting, run the [signal and calibration tests](setup.md#verify-and-calibrate).
