import asyncio
import json
import logging
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.energy import async_get_manager
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import async_initialize_recorder
from homeassistant.setup import async_setup_component

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "sensor.feather_pulse_data"

LEGACY_STATS = {
    "gwf_meter:wasser": ("gwf_meter:water_consumption", "m³", "volume", 2.5),
    "gwf_meter:wasserkosten": ("gwf_meter:water_cost", "CHF", None, 8.0),
}


async def legacy_rows(hass):
    """Return the metadata IDs and values of rows predating the test archive."""
    from sqlalchemy import text

    def read():
        with get_instance(hass).engine.connect() as connection:
            return {
                row[0]: tuple(row[1:])
                for row in connection.execute(
                    text(
                        "SELECT m.statistic_id, m.id, s.id, s.start_ts, s.state, s.sum "
                        "FROM statistics_meta m JOIN statistics s ON s.metadata_id = m.id "
                        "WHERE m.source = 'gwf_meter' AND s.start_ts = 1577836800"
                    )
                )
            }

    return await get_instance(hass).async_add_executor_job(read)


async def check_reading_reminders(hass, entry, menu):
    from homeassistant.components import persistent_notification
    from homeassistant.util import dt as dt_util

    meter = entry.runtime_data
    options = hass.config_entries.options
    today = dt_util.now().replace(hour=10, minute=0, second=0, microsecond=0)
    baseline = today - timedelta(days=180)
    real_view = meter.view
    meter.view = {**real_view, "last_reading_ms": int(baseline.timestamp() * 1000)}
    form = await menu("reading_reminder")
    assert {k.schema: k.default() for k in form["data_schema"].schema} == {
        "reading_reminder_enabled": True, "reading_interval_days": 90,
    }
    options.async_abort(form["flow_id"])
    with patch.object(dt_util, "now", return_value=today), patch.object(meter, "notify", wraps=meter.notify) as notify:
        # Catch up only the latest due period. Repeated sensor packets do not re-notify.
        meter.update_reading_reminder(today)
        meter.update_reading_reminder(today)
        notify.assert_called_once_with("reading_reminder", days=90)
        assert meter.open_reading_reminder == today.date().isoformat()
        persistent_notification.async_dismiss(hass, "gwf_meter_reading_reminder")
        await hass.async_block_till_done()
        assert entry.data["reading_reminder_dismissed"] == today.date().isoformat()
        meter.update_reading_reminder(today)
        notify.assert_called_once()
        meter.update_reading_reminder(today + timedelta(days=90))
        assert notify.call_count == 2

        form = await menu("reading_reminder")
        result = await options.async_configure(form["flow_id"], {"reading_reminder_enabled": False, "reading_interval_days": 30})
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        assert meter.next_reading_reminder is None and meter.open_reading_reminder is None
        assert entry.options["alarm_enabled"] and entry.options["alarm_duration_minutes"] == 20

        form = await menu("reading_reminder")
        await options.async_configure(form["flow_id"], {"reading_reminder_enabled": True, "reading_interval_days": 30})
        await hass.async_block_till_done()
        assert meter.open_reading_reminder is None
        assert meter.next_reading_reminder == (today + timedelta(days=30)).date().isoformat()
        future = today + timedelta(days=30)
        meter.update_reading_reminder(future)
        notify.assert_called_with("reading_reminder", days=30)
        # A new physical reading clears the reminder and starts a new interval.
        meter.view = {**real_view, "last_reading_ms": int(future.timestamp() * 1000)}
        meter.update_reading_reminder(future)
        assert meter.open_reading_reminder is None
        assert meter.next_reading_reminder == (future + timedelta(days=30)).date().isoformat()
    meter.view = real_view
    meter.update_reading_reminder(dt_util.now())


async def main(folder, restarting=False):
    cfg = Path(folder)
    if not restarting:
        (cfg / "custom_components").symlink_to(
            ROOT / "custom_components", target_is_directory=True
        )
    sys.path.insert(0, str(cfg))
    hass = HomeAssistant(str(cfg))
    conf = {
        "homeassistant": {"country": "CH", "time_zone": "Europe/Zurich"},
        "recorder": {},
    }
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, conf)
    assert await bootstrap.async_load_base_functionality(hass)
    async_initialize_recorder(hass)
    assert await async_setup_component(hass, "homeassistant", conf)
    assert await async_setup_component(hass, "recorder", conf)
    if restarting:
        assert await async_setup_component(hass, "gwf_meter", conf)
        await hass.async_start()
        try:
            await hass.async_block_till_done()
            (entry,) = hass.config_entries.async_entries("gwf_meter")
            entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
            assert entry.version == 2 and len(entries) == 10
            assert {item.unique_id.removeprefix(f"{entry.entry_id}_") for item in entries} == {
                "meter_reading", "water_flow", "calibration_factor", "reading_deviation",
                "reading_deviation_percent", "water_tariff", "enter_meter_reading",
                "continuous_use", "save_reading", "calibration_status",
            }
            assert (cfg / "gwf_water.sqlite3").exists()
            assert not (cfg / "gwf_wasser.sqlite3").exists()
            assert hass.states.get("sensor.custom_water_meter_reading") is not None
            assert entry.runtime_data.view["readings"] == 4
            assert entry.options["reading_interval_days"] == 30
            assert entry.options["reading_reminder_enabled"]
            assert entry.data["reading_reminder_dismissed"]
            assert entry.options["alarm_duration_minutes"] == 20
            assert entry.runtime_data.view["price"] == 4.2
            assert entry.runtime_data.view["pulses"] == 6200
            assert not entry.runtime_data.view["online"]
            hass.states.async_set(SOURCE, "b2345678:6100:8")
            await hass.async_block_till_done()
            assert entry.runtime_data.view["pulses"] == 6208
            print(
                "PASS: cold HA restart plus Feather reboot with older flash checkpoint.",
                flush=True,
            )
        finally:
            await hass.async_stop()
        return
    hass.config.language = "de"
    await hass.async_start()
    try:
        for old, (_, unit, unit_class, value) in LEGACY_STATS.items():
            async_add_external_statistics(
                hass,
                {
                    "statistic_id": old,
                    "source": "gwf_meter",
                    "name": old,
                    "unit_of_measurement": unit,
                    "unit_class": unit_class,
                    "has_sum": True,
                    "mean_type": StatisticMeanType.NONE,
                },
                [
                    {
                        "start": datetime(2020, 1, 1, tzinfo=UTC),
                        "sum": value,
                        "state": value,
                    }
                ],
            )
        await get_instance(hass).async_block_till_done()
        old_rows = await legacy_rows(hass)
        assert old_rows.keys() == LEGACY_STATS.keys()
        energy = await async_get_manager(hass)
        water = {
            "type": "water",
            "name": "Main",
            "stat_energy_from": "gwf_meter:wasser",
            "stat_cost": "gwf_meter:wasserkosten",
            "stat_rate": "sensor.flow",
            "number_energy_price": None,
            "entity_energy_price": None,
        }
        washer = {
            "stat_consumption": "sensor.washer",
            "included_in_stat": "gwf_meter:wasser",
        }
        await energy.async_update(
            {"energy_sources": [water], "device_consumption_water": [washer]}
        )
        source_row = er.async_get(hass).async_get_or_create(
            "sensor", "esphome", "reader-pulses", suggested_object_id=SOURCE.split(".")[1]
        )
        assert source_row.entity_id == SOURCE
        result = await hass.config_entries.flow.async_init(
            "gwf_meter", context={"source": "user"}
        )
        assert result["type"] == "form", result
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"source": SOURCE}
        )
        assert result["type"] == "create_entry", result
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state.value == "loaded", entry
        assert await legacy_rows(hass) == {
            LEGACY_STATS[old][0]: values for old, values in old_rows.items()
        }
        assert energy.data["energy_sources"] == [
            {
                **water,
                "stat_energy_from": "gwf_meter:water_consumption",
                "stat_cost": "gwf_meter:water_cost",
            }
        ]
        assert energy.data["device_consumption_water"] == [
            {**washer, "included_in_stat": "gwf_meter:water_consumption"}
        ]
        registry = er.async_get(hass)
        entries = er.async_entries_for_config_entry(registry, entry.entry_id)
        assert {entity.entity_id for entity in entries} == {
            "sensor.gwf_water_meter_calibration_status",
            "sensor.gwf_water_meter_meter_reading",
            "sensor.gwf_water_meter_water_flow",
            "sensor.gwf_water_meter_reading_deviation",
            "sensor.gwf_water_meter_reading_deviation_percentage",
            "sensor.gwf_water_meter_calibration_factor",
            "number.gwf_water_meter_enter_meter_reading",
            "number.gwf_water_meter_water_tariff",
            "button.gwf_water_meter_save_reading",
            "binary_sensor.gwf_water_meter_continuous_water_use",
        }
        reading_id = "sensor.gwf_water_meter_meter_reading"
        assert registry.async_get(reading_id).original_name == "Zählerstand"
        meter = entry.runtime_data
        print("Loaded", entry.state, flush=True)
        from homeassistant.helpers.translation import async_get_translations

        for language, reading_name, save_label in (
            ("en", "Meter reading", "Save meter reading"),
            ("de", "Zählerstand", "Ablesung speichern"),
        ):
            entity_labels = await async_get_translations(
                hass, language, "entity", {"gwf_meter"}
            )
            actions = await async_get_translations(
                hass, language, "services", {"gwf_meter"}
            )
            assert (
                entity_labels["component.gwf_meter.entity.sensor.meter_reading.name"]
                == reading_name
            )
            assert (
                actions["component.gwf_meter.services.save_reading.name"]
                == save_label
            )

        # Seed a previous day using the same archive input format as live ESPHome.
        import custom_components.gwf_meter as gwf

        H = 3600000
        start = (gwf.now_ms() // H - 5) * H

        def iso(t):
            return datetime.fromtimestamp(t / 1000, UTC).isoformat()

        def seed():
            for n, count in enumerate([0, 1000, 3000, 6000, 6100]):
                meter.archive.ingest(start + n * H + 500, "a2345678:0:" + str(count))

        await meter.job(seed)
        call = hass.services.async_call

        async def anchor(t, v, replace=False):
            await call(
                "gwf_meter",
                "save_reading",
                {"timestamp": iso(t), "reading": v, "replace": replace},
                blocking=True,
            )

        await anchor(start + 1000, 120.049)
        assert meter.view["calibration_status"] == "second_reading_due"
        assert entry.data["calibration_reminder_sent"]
        await anchor(start + 3 * H + 1000, 120.249)
        assert meter.view["calibration_status"] == "calibrated"
        assert meter.view["reference_pulses"] == 6000 and meter.view["reference_litres"] == 200

        async def hour_data():
            from sqlalchemy import text

            def query():
                with get_instance(hass).engine.connect() as connection:
                    return connection.execute(
                        text(
                            "select m.statistic_id, s.start_ts, s.sum, s.state from statistics s join statistics_meta m on s.metadata_id=m.id where m.source='gwf_meter' and s.start_ts >= :start order by m.statistic_id,s.start_ts"
                        ),
                        {"start": (start - H) / 1000},
                    ).all()

            return await get_instance(hass).async_add_executor_job(query)

        before = await hour_data()
        assert len(before) == 12, before
        factor = 6000 / 200
        assert abs(meter.view["factor"] - factor) < 0.000001, meter.view
        await anchor(start + H + 1000, 120.109)
        after = await hour_data()
        assert len(after) == len(before) and before != after, (before, after)
        vals = {
            int(t * 1000): v
            for k, t, v, _ in after
            if k == "gwf_meter:water_consumption"
        }
        costs = {
            int(t * 1000): v for k, t, v, _ in after if k == "gwf_meter:water_cost"
        }
        assert (
            abs(vals[start + H] - 0.06) < 1e-8
            and abs(vals[start + 3 * H] - 0.200) < 1e-8
        ), vals
        assert abs(costs[start + 3 * H] - 0.64) < 1e-8, costs
        assert abs(meter.view["factor"] - factor) < 0.000001, meter.view
        history = await call(
            "gwf_meter",
            "get_history",
            {"start": iso(start), "end": iso(start + 5 * H)},
            blocking=True,
            return_response=True,
        )
        assert len(history["points"]) == 8, history
        hass.states.async_set(SOURCE, "a2345678:0:6200")
        await hass.async_block_till_done()
        ids = [i for i in hass.states.async_entity_ids() if "gwf" in i]
        number = next(i for i in ids if i.endswith("_enter_meter_reading"))
        price = next(i for i in ids if i.endswith("_water_tariff"))
        price_state = hass.states.get(price)
        assert (
            float(price_state.state) == 3.2
            and price_state.attributes["unit_of_measurement"] == "CHF/m³"
        )
        await call(
            "number", "set_value", {"entity_id": price, "value": 4.2}, blocking=True
        )
        assert float(hass.states.get(price).state) == 4.2
        button = next(i for i in ids if i.startswith("button."))
        await call(
            "number", "set_value", {"entity_id": number, "value": 120.26}, blocking=True
        )
        preview_l = next(i for i in ids if i.endswith("reading_deviation"))
        preview_pct = next(i for i in ids if i.endswith("reading_deviation_percentage"))
        from homeassistant.exceptions import ServiceValidationError
        await call("number", "set_value", {"entity_id": number, "value": 132.6}, blocking=True)
        try:
            await call("button", "press", {"entity_id": button}, blocking=True)
        except ServiceValidationError as err:
            assert err.translation_key == "confirm_button" and "estimate" in err.translation_placeholders
        else:
            raise AssertionError("Unusual reading was accepted without confirmation")
        assert meter.view["readings"] == 3
        await call("number", "set_value", {"entity_id": number, "value": 120.26}, blocking=True)
        assert hass.states.get(preview_l).state not in ("unknown", "unavailable")
        assert hass.states.get(preview_pct).state not in ("unknown", "unavailable")
        await call("button", "press", {"entity_id": button}, blocking=True)
        assert meter.view["readings"] == 4, meter.view
        options = hass.config_entries.options

        async def menu(key):
            form = await options.async_init(entry.entry_id)
            return await options.async_configure(form["flow_id"], {"next_step_id": key})

        alarm = await menu("continuous_use_alarm")
        assert {k.schema: k.default() for k in alarm["data_schema"].schema} == {
            "alarm_enabled": True, "alarm_duration_minutes": 120,
        }
        saved = await options.async_configure(
            alarm["flow_id"], {"alarm_enabled": False, "alarm_duration_minutes": 15}
        )
        assert saved["type"] == "create_entry"
        await hass.async_block_till_done()
        assert meter.sustained is False and entry.options["alarm_duration_minutes"] == 15
        # Isolate a steady, synthetic flow from the reader's live session.
        original_flow = meter.flow
        meter.flow = gwf.Flow()
        t = gwf.now_ms()
        for minute in range(17):
            meter.flow.observe(t - (16 - minute) * 60_000, "test", minute * 30)
        meter.update_flow(t)
        assert meter.flow_rate > 0 and meter.sustained is False
        alarm = await menu("continuous_use_alarm")
        await options.async_configure(alarm["flow_id"], {"alarm_enabled": True, "alarm_duration_minutes": 15})
        await hass.async_block_till_done()
        assert meter.sustained is True
        alarm = await menu("continuous_use_alarm")
        await options.async_configure(alarm["flow_id"], {"alarm_enabled": True, "alarm_duration_minutes": 20})
        await hass.async_block_till_done()
        assert meter.sustained is False
        meter.flow = original_flow
        await check_reading_reminders(hass, entry, menu)

        report = await menu("energy_check")
        assert report["step_id"] == "energy_check" and "gwf_meter:water_consumption" not in report["description_placeholders"]["report"], report
        options.async_abort(report["flow_id"])
        messages = []
        async def phone(call):
            messages.append(call.data)
        hass.services.async_register("notify", "mobile_app_test_phone", phone)
        form = await menu("mobile_alerts")
        saved = await options.async_configure(form["flow_id"], {
            "reading_reminder_phone": "mobile_app_test_phone", "continuous_use_phone": "mobile_app_test_phone"})
        assert saved["type"] == "create_entry"
        for kind in ("reading_reminder", "continuous_use"):
            meter.mobile.issue(kind, "Synthetic title", "Synthetic message", "2026-01-02" if kind == "reading_reminder" else None)
            await hass.async_block_till_done()
        meter.mobile.issue("reading_reminder", "Synthetic title", "Synthetic message", "2026-01-02")
        await hass.async_block_till_done()
        assert len(messages) == 2 and messages[0]["data"]["url"].startswith("/config/devices/device/")
        # An ordinary restart/export has no work once the durable checkpoint is caught up.
        with patch.object(meter.archive, "hours", side_effect=AssertionError("unneeded export")):
            await meter.export()

        journal = await menu("journal")
        choices = next(iter(journal["data_schema"].schema.values())).config["options"]
        assert len(choices) == 4 and "≈" in choices[0]["label"], choices
        edit = await options.async_configure(
            journal["flow_id"], {"row": choices[0]["value"]}
        )
        assert edit["step_id"] == "correct_reading", edit
        saved = await options.async_configure(edit["flow_id"], {"reading": 120.2601})
        assert saved["type"] == "create_entry", saved
        tariff = await menu("tariff")
        saved = await options.async_configure(
            tariff["flow_id"], {"date": "2020-01-01", "price": 3.0}
        )
        assert saved["type"] == "create_entry" and meter.view["price"] == 4.2
        changed_costs = await hour_data()
        latest = max(
            (t, v) for k, t, v, _ in changed_costs if k == "gwf_meter:water_cost"
        )[1]
        assert latest < max(costs.values())
        renamed_source = "sensor.renamed_water_pulse_data"
        registry.async_update_entity(SOURCE, new_entity_id=renamed_source)
        await hass.async_block_till_done()
        assert meter.source == renamed_source and entry.data["source_registry_id"] == source_row.id
        assert entry.data["source"] == renamed_source
        hass.states.async_remove(SOURCE)  # The synthetic source has no ESPHome entity object.
        hass.states.async_set(renamed_source, "a2345678:0:6200")
        await hass.async_block_till_done()
        assert meter.view["online"] and meter.view["pulses"] == 6200
        registry.async_update_entity(renamed_source, new_entity_id=SOURCE)
        await hass.async_block_till_done()
        new_source = "sensor.replacement_water_pulse_data"
        form = await hass.config_entries.flow.async_init(
            "gwf_meter", context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        result = await hass.config_entries.flow.async_configure(form["flow_id"], {"source": new_source})
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert entry.runtime_data.source == new_source and entry.runtime_data.view["readings"] == 4
        form = await hass.config_entries.flow.async_init(
            "gwf_meter", context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        await hass.config_entries.flow.async_configure(form["flow_id"], {"source": SOURCE})
        await hass.async_block_till_done()
        registry.async_update_entity(
            reading_id, new_entity_id="sensor.custom_water_meter_reading"
        )
        await hass.async_block_till_done()
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("sensor.custom_water_meter_reading") is not None
        assert (
            entry.runtime_data.view["readings"] == 4
            and entry.runtime_data.view["pulses"] == 6200
        ), entry.runtime_data.view
        print(
            "PASS: setup, manual UI and dated action, archive query, historical water/cost upserts and restart.",
            flush=True,
        )
    finally:
        await hass.async_stop()


def stage_v1_upgrade(folder):
    """Recreate the v1 registry and archive layout before the cold restart."""
    cfg = Path(folder)
    (cfg / "gwf_water.sqlite3").rename(cfg / "gwf_wasser.sqlite3")
    store = cfg / ".storage/core.config_entries"
    entries = json.loads(store.read_text())
    entry, = (e for e in entries["data"]["entries"] if e["domain"] == "gwf_meter")
    entry["version"] = 1
    store.write_text(json.dumps(entries))
    store = cfg / ".storage/core.entity_registry"
    registry = json.loads(store.read_text())
    old = {
        "meter_reading": "volume", "calibration_factor": "factor", "water_flow": "durchfluss",
        "reading_deviation": "vorschau", "reading_deviation_percent": "vorschau_prozent",
        "enter_meter_reading": "eingabe", "water_tariff": "wassertarif",
        "continuous_use": "dauerverbrauch", "save_reading": "speichern",
    }
    registry["data"]["entities"] = [
        item for item in registry["data"]["entities"]
        if item["platform"] != "gwf_meter" or item["translation_key"] != "calibration_status"
    ]
    for item in registry["data"]["entities"]:
        if item["platform"] == "gwf_meter":
            prefix = entry["entry_id"] + "_"
            item["unique_id"] = prefix + old[item["unique_id"].removeprefix(prefix)]
    store.write_text(json.dumps(registry))


logging.basicConfig(level=logging.WARNING)
if __name__ == "__main__":
    if len(sys.argv) > 1:
        asyncio.run(main(sys.argv[1], restarting=True))
    else:
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(main(folder))
            stage_v1_upgrade(folder)
            subprocess.run([sys.executable, __file__, folder], check=True, timeout=60)
