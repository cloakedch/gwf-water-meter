# GWF Water Meter

Read a mechanical **GWF MTK3coder MP** without opening the meter. A strap holds a three-axis magnetometer against the register. An ESP32 Feather counts field cycles locally and sends cumulative pulses to Home Assistant over Wi-Fi. Manual dial readings correct the historical volume and cost totals.

<a href="docs/img/installed-reader.jpg"><img src="docs/img/installed-reader.jpg" width="640" alt="Front view of the installed reader. The slim white sensor housing sits under the strap at the front of the blue lid. The larger Feather housing sits behind it."></a>

The black strap holds both white housings around the register. [See the strap and cable routing in the mounting guide](docs/mounting.md#sensor).

## Is this your meter?

<a href="docs/img/gwf-mtk3coder-mp.jpg"><img src="docs/img/gwf-mtk3coder-mp.jpg" width="480" alt="Tested GWF MTK3coder MP with its blue lid open. The model name is printed on the lower left rim. The reading and serial number are covered."></a>

Look for **MTK3coder MP** on the lower left rim and **GWF**, **MultiProtocol**, **IEC** and **M-Bus** on the dial. This is the meter used to test the project. On a similar-looking meter, check the ring dimensions and test for a repeating magnetic signal during water use before printing. [Mounting and signal checks](docs/mounting.md#check-the-meter-before-printing)

*Photos by cloakedch, [CC BY 4.0](LICENSES/CC-BY-4.0.txt).*

| Build or use it | Where to start |
| --- | --- |
| Check compatibility and order parts | [DigiKey shopping list](docs/parts.md) · [DigiKey CSV](hardware/digikey.csv) · [Optional AccuSwiss 500 mAh backup battery, part 25487](https://www.accuswiss.ch/en/Akku-902030-092030-3.7V-500mAh-Li-Polymer-JST-PH-2.00mm-Stecker/25487) |
| Print the housings and fit them | [Mounting and printing guide](docs/mounting.md) · [Six STL files](hardware/stl) · [Editable OpenSCAD model](hardware/enclosures.scad) |
| Flash and calibrate the reader | [Setup and calibration](docs/setup.md) · [ESPHome firmware](esphome/water-meter.yaml) |
| Install and use the integration | [Marketplace installation and operation](docs/home-assistant.md) |

The Home Assistant integration includes English and German UI translations.

## Before you print

![Sensor position, brass support and utility reading head](docs/img/mounting.svg)

The mount was designed for a **72 mm circular plastic register**, **15 mm** of exposed ring height and a brass shoulder projecting about **7 mm**. Measure the round section away from the projecting utility reading head. You can use a smartphone with a magnetometer to find the mounting spot. See [how to hold the phone and compare the signal with the tap off and running](docs/mounting.md#check-the-meter-before-printing). Mounting position affects the thresholds. Other meters marked “GWF” may have different geometry or no usable signal.

## Install in Home Assistant

[Open the repository in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=cloakedch&repository=gwf-water-meter&category=integration) and download the integration. Follow any restart prompt, then [set up GWF Water Meter](https://my.home-assistant.io/redirect/config_flow_start/?domain=gwf_meter) and select the Feather's **Water pulse data** entity. The firmware and printable hardware are separate downloads. Tested with Home Assistant Core 2026.12.0 and ESPHome 2026.11.2.

## What you get

![Illustrated Home Assistant example showing the live meter reading, flow and how to save a dial reading.](docs/img/using-the-reader.svg)

- A live reading in m³, rolling flow in L/min, and an alert for two hours of sustained use.
- A reading journal that keeps the original estimate, shows deviation, and lets you correct an entry.
- Reconciled hourly water and cost statistics for the Energy dashboard. Prices use CHF/m³.
- A local 30-second signal test, battery voltage monitoring, and no continuous stream of raw magnetic data into Recorder.

This independent community project reads magnetic field changes. The utility can continue using the original reading head. Keep its coupling surface and the register lid accessible.

Software and tests: [MIT](LICENSE). Hardware, drawings, project artwork and documentation: [CC BY 4.0](LICENSES/CC-BY-4.0.txt), attributed to **cloakedch and contributors**. GWF is referenced to identify the compatible meter.
