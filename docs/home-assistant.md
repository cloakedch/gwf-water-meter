# Home Assistant

The integration provides English and German translations for setup, options, entity names, actions and validation messages. Setup and action labels follow the user interface language. Home Assistant uses its system language for entity display names and shared notifications. New entities use English ID suffixes in every language. With the default device name, the meter reading is `sensor.gwf_water_meter_meter_reading` and the flow rate is `sensor.gwf_water_meter_water_flow`. Updates preserve existing IDs so dashboard and automation references keep working. ESPHome firmware labels and external statistic names are independent of the user profile. Custom entity names take precedence.

## Install

1. Open the [Marketplace repository](https://my.home-assistant.io/redirect/marketplace_repository/?owner=cloakedch&repository=gwf-water-meter&category=integration). Alternatively use **Settings → Marketplace → Custom repositories**, enter `https://github.com/cloakedch/gwf-water-meter` and select **Integration**. Home Assistant may ask you to connect GitHub to add a custom repository.
2. Download the release and follow the restart prompt if shown. Under **Settings → Devices & services → Add integration**, select **GWF Water Meter**. Select the ESPHome **Water pulse data** sensor. Its format is `boot_id:counter_at_boot:pulses_since_boot`.
3. With the dial stationary for at least 20 seconds, enter the absolute dial reading in m³ in **Enter meter reading**. Press **Save reading** while the dial is still. Enter whole cubic metres and decimal litres together, e.g. 10.120 m³ for ten cubic metres and 120 litres.
4. After the first completed hour, configure one water source for this physical meter in the Energy dashboard. Use the selections below to avoid double counting.

| Energy dashboard setting | What to select | Unit |
| --- | --- | --- |
| Water consumption | **Water consumption** (`gwf_meter:water_consumption`) | m³ |
| Water cost | Use an existing total cost statistic: **GWF corrected water cost** (`gwf_meter:water_cost`) | CHF |
| Flow rate (optional) | **Water flow** from the integration | L/min |

The reader's **Water consumption - raw** sensor converts 31,400 pulses to 1 m³. It is useful for comparison with the corrected series. Adding both as water sources would count the same meter twice.

## Readings, flow and prices

The live estimate starts at 31.4 pulses/L. Automatic calibration uses adjacent readings with positive measured volume, at least 50 pulses, and an interval factor between half and twice the preceding calibration factor (inclusive). The factor is the sum of those pulses divided by their measured litres. Between two manual readings, each archived pulse increment receives its share of the measured volume. For example, 25% of the pulses between two readings 200 L apart represents 50 L. Home Assistant's Energy dashboard uses the corrected hourly totals. The ordinary live-entity history retains the value displayed at the time.

![Worked example: the dial increases by 200 L over three hours. Pulse shares of 25%, 50% and 25% allocate 50 L, 100 L and 50 L to those hours.](img/hourly-correction.svg)

Enter a new dial value to see the signed deviation in litres and as a percentage of mechanical consumption since the previous reference. **Save reading** commits it. If the difference from the pulse estimate exceeds both 100 L and 50% of the estimate for this interval, check the two litre values. Correct the entry or press Save reading again within two minutes. The journal asks for explicit confirmation. The save_reading action accepts confirm_unusual: true after verification; this never bypasses chronological or range checks. Open **Configure → Reading journal and corrections** to edit a stored entry. The save notification shows the factor before and after saving, the pulses and the litres for this interval. A suspicious interval still anchors the physical meter and corrects historical consumption; it is withheld from the factor used to estimate future consumption. To approve that specific interval after checking the reader, open its ending reading in the journal, select **Use this interval for calibration** and save. Editing either endpoint or splitting the interval clears its approval. The original estimate for each entry remains available.

**Water tariff** saves an immediate change in CHF/m³. Include both volumetric water and wastewater charges when appropriate. The initial value is 3.20 CHF/m³; set your own tariff. To backdate or schedule a change use **Configure → Tariff with effective date**. The date starts at local midnight. Fixed fees are outside this calculation.

**Calibration status** shows whether the integration needs its first reading, is using the initial factor, recommends another reading, or has calculated a factor from dial readings. After roughly 100 estimated litres with the initial factor, a one-time notification prompts you to take another mechanical reading. Saving a usable reference shows the measured litres, corresponding pulse count and pulses per litre; these also remain on the status sensor. Calibration uses the cumulative pulse count stored with each reading, across Home Assistant and Feather restarts. Intervals with zero pulses or zero measured volume do not contribute to the factor. If water flows while the reader is powered off, the dial includes that water but the reader can miss pulses, which can bias the factor.

**Meter reading reminder** is enabled by default. Open **Configure → Meter reading reminder** to turn it on or off independently of the continuous-use alarm and set an interval of 1–3650 whole days (default 90). Home Assistant sends a notification at 09:00 local time on the due date. The interval starts from the newest saved mechanical reading, or the setup date if no reading exists. The next scheduled date is shown on **Calibration status**. If you dismiss a reminder without recording a reading, the following interval still applies. After downtime only the most recent outstanding reminder appears. Re-enabling resumes at the next scheduled date. The initial calibration prompt after approximately 100 litres is separate.

**Water flow** averages the last minute. Under **Configure → Continuous water use alarm**, enable or disable the alarm and set its duration in whole minutes (1 to 10,080). The default is enabled at 120 minutes. The binary sensor and notification use the same setting; flow and consumption measurements continue when the alarm is disabled. The archive retains the first and last observed flow in each episode. A reconnect or restart can bridge up to 60 seconds between pulse observations. A longer gap ends the episode. The live rate needs one minute of fresh observations after reconnection. The Feather's battery sensor reports volts; the battery is optional.

The integration remembers the pulse source's Home Assistant registry identity. A renamed entity is followed automatically, including on restart. When replacing or deleting the original source, use **Reconfigure** to select the new reader explicitly. The first packet from the replacement establishes its baseline; only subsequent increments add to the existing archive.

## Phone alerts and Energy dashboard checks

Open **Configure → Phone notifications** and select a Companion app separately for the reading reminder and continuous water use. Both destinations default to off. The existing alert switches and intervals also govern phone delivery. Tapping a notification opens the meter device, where you can enter and save the dial reading. Continuous use includes the current L/min. These use ordinary app notifications and respect the phone’s notification settings.

For households that use automations to route messages, [import the phone alert blueprint](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fcloakedch%2Fgwf-water-meter%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fgwf_meter%2Fmobile_alert.yaml). Select an alert and a phone for each automation. Leave the integration's phone destination off for the same alert and phone to avoid duplicates.

Open **Configure → Check Energy dashboard** to check the first hourly water statistic, corrected water source, cost selection and whether the same reader’s raw sensor is also configured as a water source. The report is read-only. Water-consuming appliances can stay configured separately.

The integration stores export progress in the local archive. Routine restarts check for missing hours without rewriting existing values. New readings invalidate adjacent intervals; if the calibration factor or cumulative cost changes, the affected later hours are also checked. Only changed or missing values are written, and both series are verified before advancing the checkpoint. Backdated tariffs recalculate costs from their effective hour.

**Configure → Compare Energy statistics with archive** checks the values of every completed hour for water and cost, including the initial zero baseline. It lists differing hours. Select the repair option to rewrite and verify those entries. The first comparison is read-only.

## Actions

Call `gwf_meter.save_reading` with `reading` in m³ and optionally `timestamp` and `replace`. Set `use_for_calibration: true` to explicitly approve the positive interval ending at that reading. Call `gwf_meter.review_statistics` for the full comparison, or pass `repair: true` to apply it. The response counts distinct affected hours and lists continuous UTC millisecond ranges with exclusive end times. Call `gwf_meter.get_history` with `start`, `end`, an optional `limit` and `readings_only`. Its response contains `points` and the next inclusive cursor `next_start_ms`. Each point contains `utc_ms`, `timestamp`, `pulses`, `m3` and `status`.

## Outages and backup

The working archive is `/config/gwf_water.sqlite3`. Include it in a Home Assistant configuration backup. Changes to the integration folder do not replace the archive. If the Feather stays powered through a Wi-Fi or Core outage, its next packet includes the missed count. Exact timing within the gap is unavailable. Pulses spanning several hours are assigned to the reconnection hour. If the Feather also loses power, increments since its most recent flash checkpoint can be lost. The default flash interval is five minutes.

If a mechanical reading has advanced while the pulse counter has not, the integration accounts for the volume at the confirming reading and marks the gap. The service for corrected history supports time ranges and pagination, including manual readings only. Never publish a live archive or your ESPHome secrets when reporting an issue.
