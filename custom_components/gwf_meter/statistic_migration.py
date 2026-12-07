"""Move the original German statistic IDs to their English equivalents."""

import asyncio
from concurrent.futures import Future
from dataclasses import dataclass

from homeassistant.components.energy import async_get_manager
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.tasks import RecorderTask
from homeassistant.helpers.recorder import session_scope

from .const import DOMAIN, WATER_CONSUMPTION_ID, WATER_COST_ID

RENAMES = {
    f"{DOMAIN}:wasser": WATER_CONSUMPTION_ID,
    f"{DOMAIN}:wasserkosten": WATER_COST_ID,
}


@dataclass(slots=True)
class RenameStatistics(RecorderTask):
    done: Future[None]

    def run(self, instance):
        if not self.done.set_running_or_notify_cancel():
            return
        try:
            # The source-aware rename runs on Recorder's writer thread. Both
            # series keep their metadata primary keys and all associated rows.
            manager = instance.statistics_meta_manager
            with session_scope(session=instance.get_session()) as session:
                for old, new in RENAMES.items():
                    existing = manager.get(session, old)
                    if existing is None:
                        continue
                    if existing[1]["source"] != DOMAIN or manager.get(session, new):
                        raise ValueError(f"Cannot safely rename {old} to {new}")
                    manager.update_statistic_id(session, DOMAIN, old, new)
        except Exception as err:
            self.done.set_exception(err)
        else:
            self.done.set_result(None)


async def async_migrate_statistics(hass):
    done: Future[None] = Future()
    get_instance(hass).queue_task(RenameStatistics(done))
    await asyncio.wrap_future(done)

    # Check preferences even after a previous run committed the Recorder rename.
    manager = await async_get_manager(hass)
    if not manager.data:
        return
    updates = {}
    for key, fields in (
        ("energy_sources", ("stat_energy_from", "stat_cost")),
        ("device_consumption_water", ("stat_consumption", "included_in_stat")),
    ):
        items = manager.data.get(key, [])
        updated = []
        for item in items:
            if key == "energy_sources" and item["type"] != "water":
                updated.append(item)
                continue
            changes = {
                field: RENAMES[item[field]]
                for field in fields
                if item.get(field) in RENAMES
            }
            updated.append({**item, **changes} if changes else item)
        if updated != items:
            updates[key] = updated
    if updates:
        await manager.async_update(updates)
