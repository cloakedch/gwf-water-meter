"""Read-only checks for this physical meter's Energy dashboard setup."""

from homeassistant.components.energy import async_get_manager
from homeassistant.components.recorder import get_instance
from homeassistant.helpers import entity_registry as er

from .const import WATER_CONSUMPTION_ID, WATER_COST_ID
from .statistics_export import latest_consumption_hour


async def check_energy(hass, meter):
    recorder = get_instance(hass)
    first = await meter.job(meter.archive.first_hour)
    latest = await recorder.async_add_executor_job(latest_consumption_hour, hass)
    manager = await async_get_manager(hass)
    prefs = manager.data or {}
    sources = [
        item for item in prefs.get("energy_sources", []) if item.get("type") == "water"
    ]
    registry = er.async_get(hass)
    source = registry.async_get(meter.source) if meter.source else None
    raw = set()
    if source and source.device_id:
        for entity in er.async_entries_for_device(registry, source.device_id):
            if entity.platform == "esphome" and (
                entity.original_name == "Water consumption - raw"
                or entity.unique_id.endswith("water_consumption_raw")
                or entity.entity_id.endswith("_water_consumption_raw")
            ):
                raw.add(entity.entity_id)
    keys = []
    if first is None:
        keys.append("first_reading")
    elif latest is None or latest * 1000 < first:
        keys.append("wait_hour")
    else:
        keys.append("statistics_ok")
    corrected = [
        s for s in sources if s.get("stat_energy_from") == WATER_CONSUMPTION_ID
    ]
    keys.append("source_ok" if corrected else "source_missing")
    if any(s.get("stat_energy_from") in raw for s in sources):
        keys.append("raw_duplicate" if corrected else "raw_only")
    elif not raw:
        keys.append("raw_unknown")
    if corrected and not any(s.get("stat_cost") == WATER_COST_ID for s in corrected):
        keys.append("check_cost")
    return keys
