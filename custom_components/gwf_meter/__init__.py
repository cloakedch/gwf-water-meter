"""Reconcile a GWF water meter with physical readings."""

import asyncio
import logging
from datetime import UTC, datetime
from time import time_ns

import probatio as vol
from homeassistant.components import persistent_notification
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STOP,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_utc_time_change,
)
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLATFORMS, WATER_CONSUMPTION_ID, WATER_COST_ID
from .model import HOUR, PACKET, Archive, Flow
from .statistic_migration import async_migrate_statistics

_LOGGER = logging.getLogger(__name__)
SIGNAL = DOMAIN + "_updated"


def now_ms():
    return time_ns() // 1_000_000


def timestamp(value):
    if isinstance(value, int):
        return value
    dt = value if isinstance(value, datetime) else dt_util.parse_datetime(value)
    if dt is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_time"
        )
    if dt.tzinfo is None:
        zone = dt_util.DEFAULT_TIME_ZONE
        dt = dt.replace(tzinfo=zone)
        if dt.utcoffset() != dt.replace(fold=1).utcoffset():
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="offset_required"
            )
    return int(dt.timestamp() * 1000)


class Meter:
    def __init__(self, hass, source):
        self.hass = hass
        self.source = source
        self.archive = Archive(hass.config.path("gwf_water.sqlite3"))
        self.lock = asyncio.Lock()
        self.export_lock = asyncio.Lock()
        self.view = {}
        self.draft = None
        self.flow = Flow()
        self.flow_rate = self.sustained = None
        self.next_hour = None
        self.statistics_ready = False
        self.active = True
        self.notification_text = {}

    async def job(self, method, *args):
        return await self.hass.async_add_executor_job(method, *args)

    async def refresh(self):
        self.view = await self.job(self.archive.snapshot, now_ms())
        async_dispatcher_send(self.hass, SIGNAL)

    @callback
    def update_flow(self, t):
        was_active = self.sustained
        self.flow_rate, self.sustained = self.flow.values(t, self.view["factor"])
        if self.sustained and not was_active:
            persistent_notification.async_create(
                self.hass,
                self.notification_text[
                    f"component.{DOMAIN}.issues.continuous_use.description"
                ],
                title=self.notification_text[
                    f"component.{DOMAIN}.issues.continuous_use.title"
                ],
                notification_id="gwf_meter_continuous_water_use",
            )

    async def clock(self, when):
        async with self.lock:
            if self.active:
                self.update_flow(int(when.timestamp() * 1000))
                async_dispatcher_send(self.hass, SIGNAL)

    async def feed(self, t, state):
        packet = state.state if state and not state.attributes.get("restored") else None
        if packet in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            packet = None
        async with self.lock:
            if not self.active:
                return
            if packet is not None and not PACKET.fullmatch(packet):
                _LOGGER.warning(
                    "Invalid packet from %s. Select the Water pulse data entity.",
                    self.source,
                )
                packet = None
            await self.job(self.archive.ingest, t, packet)
            await self.refresh()
            self.flow.observe(
                t, packet.split(":", 1)[0] if packet else None, self.view["pulses"]
            )
            self.update_flow(t)
            async_dispatcher_send(self.hass, SIGNAL)

    async def record(self, value, t=None, replace=False, expected=None):
        async with self.lock:
            now = now_ms()
            try:
                await self.job(
                    self.archive.record,
                    now if t is None else t,
                    value,
                    now,
                    replace,
                    expected,
                )
            except ValueError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key=str(err)
                ) from err
            self.draft = None
            await self.refresh()
        await self.export(full=True)

    async def set_price(self, value, when=None):
        async with self.lock:
            try:
                await self.job(
                    self.archive.set_price,
                    now_ms() if when is None else when,
                    value,
                    when is not None,
                )
            except ValueError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key=str(err)
                ) from err
            await self.refresh()

        if when is not None and when < now_ms():
            await self.export(full=True)

    async def export(self, full=False):
        async with self.export_lock:
            if not self.active:
                return
            if not self.statistics_ready:
                await async_migrate_statistics(self.hass)
                self.statistics_ready = True
            first = await self.job(self.archive.first_hour)
            if first is None:
                return
            end = now_ms() // HOUR * HOUR
            start = first if full or self.next_hour is None else self.next_hour
            # Persist only completed UTC hours. Replaying a batch replaces the same keys.
            while self.active and start < end:
                until = min(end, start + 336 * HOUR)
                batch = await self.job(self.archive.hours, start, until)
                if start == first and batch:
                    batch.insert(0, (first - HOUR, None, 0.0, 0.0))
                for statistic_id, name, unit, unit_class in [
                    (
                        WATER_CONSUMPTION_ID,
                        "Water consumption - corrected",
                        "m³",
                        "volume",
                    ),
                    (WATER_COST_ID, "GWF corrected water cost", "CHF", None),
                ]:
                    is_consumption = statistic_id == WATER_CONSUMPTION_ID
                    data = []
                    for hour, volume, total, cost in batch:
                        item = {
                            "start": datetime.fromtimestamp(hour / 1000, UTC),
                            "sum": total if is_consumption else cost,
                        }
                        if is_consumption and volume is not None:
                            item["state"] = volume
                        data.append(item)
                    if data:
                        async_add_external_statistics(
                            self.hass,
                            {
                                "statistic_id": statistic_id,
                                "source": DOMAIN,
                                "name": name,
                                "unit_of_measurement": unit,
                                "unit_class": unit_class,
                                "has_sum": True,
                                "mean_type": StatisticMeanType.NONE,
                            },
                            data,
                        )
                await get_instance(self.hass).async_block_till_done()
                start = until
            self.next_hour = end

    async def tick(self, _):
        async with self.lock:
            if self.active:
                await self.refresh()
        await self.export()

    async def heartbeat(self, _):
        async with self.lock:
            if self.active:
                await self.job(self.archive.heartbeat, now_ms())


async def async_setup(hass, config):
    def meter():
        instance = hass.data.get(DOMAIN)
        if instance is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="setup_required"
            )
        return instance

    async def record(call):
        when = call.data.get("timestamp")
        await meter().record(
            call.data["reading"],
            timestamp(when) if when is not None else None,
            call.data.get("replace", False),
        )

    async def history(call):
        m = meter()
        start, end = timestamp(call.data["start"]), timestamp(call.data["end"])
        try:
            return await m.job(
                m.archive.history,
                start,
                end,
                call.data["limit"],
                call.data["readings_only"],
            )
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key=str(err)
            ) from err

    hass.services.async_register(
        DOMAIN,
        "save_reading",
        record,
        schema=vol.Schema(
            {
                vol.Required("reading"): vol.All(vol.Coerce(float), vol.Range(min=0)),
                vol.Optional("timestamp"): vol.Any(str, int, datetime),
                vol.Optional("replace", default=False): cv.boolean,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        "get_history",
        history,
        supports_response=SupportsResponse.ONLY,
        schema=vol.Schema(
            {
                vol.Required("start"): vol.Any(str, int, datetime),
                vol.Required("end"): vol.Any(str, int, datetime),
                vol.Optional("readings_only", default=False): cv.boolean,
                vol.Optional("limit", default=1000): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=5000)
                ),
            }
        ),
    )
    return True


async def async_migrate_entry(hass, entry):
    """Keep registry rows, entity IDs, user customizations and history when upgrading registry identifiers."""
    if entry.version != 1:
        return False
    suffixes = {
        "dauerverbrauch": "continuous_use",
        "speichern": "save_reading",
        "eingabe": "enter_meter_reading",
        "wassertarif": "water_tariff",
        "volume": "meter_reading",
        "vorschau": "reading_deviation",
        "vorschau_prozent": "reading_deviation_percent",
        "durchfluss": "water_flow",
        "factor": "calibration_factor",
    }
    prefix = f"{entry.entry_id}_"

    @callback
    def migrate_entity(entity):
        if entity.platform == DOMAIN and entity.unique_id.startswith(prefix):
            if suffix := suffixes.get(entity.unique_id.removeprefix(prefix)):
                return {"new_unique_id": prefix + suffix}
        return None

    await er.async_migrate_entries(hass, entry.entry_id, migrate_entity)
    hass.config_entries.async_update_entry(entry, version=2)
    return True


async def async_setup_entry(hass, entry):
    meter = Meter(hass, entry.data["source"])
    meter.notification_text = await async_get_translations(
        hass, hass.config.language, "issues", {DOMAIN}
    )
    await meter.job(meter.archive.migrate_from, hass.config.path("gwf_wasser.sqlite3"))
    await meter.job(meter.archive.init)
    first = now_ms()
    await meter.job(meter.archive.resume, first)
    hass.data[DOMAIN] = meter
    entry.runtime_data = meter

    @callback
    def changed(event):
        state = event.data.get("new_state")
        t = int(event.time_fired.timestamp() * 1000)
        hass.async_create_task(meter.feed(t, state))

    entry.async_on_unload(async_track_state_change_event(hass, [meter.source], changed))
    await meter.feed(now_ms(), hass.states.get(meter.source))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(
        async_track_utc_time_change(hass, meter.tick, minute=0, second=20)
    )
    entry.async_on_unload(async_track_utc_time_change(hass, meter.heartbeat, second=10))

    entry.async_on_unload(
        async_track_utc_time_change(hass, meter.clock, second=[0, 15, 30, 45])
    )

    async def stop(_):
        await meter.feed(now_ms(), None)

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop))

    async def publish_after_start(_):
        await meter.export(full=True)

    entry.async_on_unload(async_at_started(hass, publish_after_start))
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    meter = entry.runtime_data
    async with meter.lock:
        meter.active = False
        await meter.job(meter.archive.ingest, now_ms(), None)
    hass.data.pop(DOMAIN, None)
    return True
