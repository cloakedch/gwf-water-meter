"""Reconcile a GWF water meter with physical readings."""

import asyncio
import logging
from datetime import UTC, datetime
from time import time_ns

import probatio as vol
from homeassistant.components import persistent_notification
from homeassistant.components.recorder import get_instance
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STOP,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_utc_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_ALARM_MINUTES,
    DEFAULT_READING_INTERVAL_DAYS,
    DOMAIN,
    PLATFORMS,
)
from .mobile_alerts import ALERT_TYPES, MobileAlerts
from .model import (
    HOUR,
    PACKET,
    Archive,
    Flow,
    UnusualReading,
    continuous_use,
    reading_reminder_dates,
    reading_reminder_day,
)
from .statistics_export import missing_ranges, sync_batch

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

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
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.source = entry.data["source"]
        self.archive = Archive(hass.config.path("gwf_water.sqlite3"))
        self.lock = asyncio.Lock()
        self.export_lock = asyncio.Lock()
        self.view = {}
        self.draft = None
        self.generation = entry.data.get("reader_generation", "initial")
        self.episode = (None, None)
        self.reading_confirmation = None
        self.flow = Flow()
        self.flow_rate = self.sustained = None
        self.export_checked = False
        self.active = True
        self.notification_text = {}
        self.mobile = MobileAlerts(hass, entry)
        self.open_reading_reminder = None
        self.next_reading_reminder = None

    async def job(self, method, *args):
        return await self.hass.async_add_executor_job(method, *args)

    async def refresh(self):
        self.view = await self.job(self.archive.snapshot, now_ms())
        self.update_reading_reminder(dt_util.now())
        if (
            self.view["calibration_status"] == "second_reading_due"
            and self.view["online"]
            and not self.entry.data.get("calibration_reminder_sent")
        ):
            if self.open_reading_reminder is None:
                self.notify("calibration_reminder")
            self.hass.config_entries.async_update_entry(
                self.entry, data={**self.entry.data, "calibration_reminder_sent": True}
            )

    @callback
    def publish(self):
        async_dispatcher_send(self.hass, SIGNAL)

    @callback
    def notify(self, key, **values):
        prefix = f"component.{DOMAIN}.issues.{key}"
        title = self.notification_text[f"{prefix}.title"]
        message = self.notification_text[f"{prefix}.description"].format(**values)
        persistent_notification.async_create(
            self.hass,
            message,
            title=title,
            notification_id=f"gwf_meter_{'continuous_water_use' if key == 'continuous_use' else key}",
        )

        if key in ALERT_TYPES:
            self.mobile.issue(
                key,
                title,
                message,
                (
                    self.open_reading_reminder
                    if key == "reading_reminder"
                    else self.episode[0]
                ),
            )

    @callback
    def update_reading_reminder(self, local_now):
        options = self.entry.options
        due = None
        self.next_reading_reminder = None
        if options.get("reading_reminder_enabled", True):
            last = self.view.get("last_reading_ms")
            reference = (
                self.entry.created_at
                if last is None
                else datetime.fromtimestamp(last / 1000, UTC)
            )
            interval = options.get(
                "reading_interval_days", DEFAULT_READING_INTERVAL_DAYS
            )
            latest, upcoming = reading_reminder_dates(
                dt_util.as_local(reference).date(),
                reading_reminder_day(local_now),
                interval,
            )
            self.next_reading_reminder = upcoming.isoformat()
            if latest is not None:
                due = latest.isoformat()
                if due <= self.entry.data.get(
                    "reading_reminder_dismissed", ""
                ) or due <= options.get("reading_reminder_resume_after", ""):
                    due = None

        if due == self.open_reading_reminder:
            return
        self.open_reading_reminder = due
        if due is None:
            self.mobile.pending.pop("reading_reminder", None)
            persistent_notification.async_dismiss(
                self.hass, "gwf_meter_reading_reminder"
            )
        else:
            # Both reminders ask for the same physical reading.
            persistent_notification.async_dismiss(
                self.hass, "gwf_meter_calibration_reminder"
            )
            self.notify("reading_reminder", days=interval)

    @callback
    def notification_changed(self, update_type, notifications):
        if (
            update_type == persistent_notification.UpdateType.REMOVED
            and "gwf_meter_reading_reminder" in notifications
            and self.open_reading_reminder
        ):
            self.hass.config_entries.async_update_entry(
                self.entry,
                data={
                    **self.entry.data,
                    "reading_reminder_dismissed": self.open_reading_reminder,
                },
            )
            self.open_reading_reminder = None
            self.mobile.pending.pop("reading_reminder", None)

    @callback
    def update_flow(self, t):
        options = self.entry.options
        minutes = options.get("alarm_duration_minutes", DEFAULT_ALARM_MINUTES)
        enabled = options.get("alarm_enabled", True)
        was_active = self.sustained
        self.flow_rate = self.flow.rate(t, self.view["factor"])
        sustained = (
            continuous_use(t, *self.episode, minutes * 60_000)
            if self.view["online"]
            else None
        )
        self.sustained = sustained if enabled else False
        if self.sustained and not was_active:
            rate = "–" if self.flow_rate is None else f"{self.flow_rate:.2f}"
            self.notify("continuous_use", minutes=minutes, flow=rate)
        if not self.sustained:
            self.mobile.pending.pop("continuous_use", None)

    async def clock(self, when):
        async with self.lock:
            if self.active:
                before = (self.flow_rate, self.sustained, self.next_reading_reminder)
                self.update_flow(int(when.timestamp() * 1000))
                self.update_reading_reminder(dt_util.as_local(when))
                self.mobile.retry()
                if before != (
                    self.flow_rate,
                    self.sustained,
                    self.next_reading_reminder,
                ):
                    self.publish()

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
            self.episode = await self.job(
                self.archive.ingest, t, packet, self.generation
            )
            await self.refresh()
            self.flow.observe(
                t, packet.split(":", 1)[0] if packet else None, self.view["pulses"]
            )
            self.update_flow(t)
            self.publish()

    async def record(
        self,
        value,
        t=None,
        replace=False,
        expected=None,
        confirm_unusual=False,
        use_for_calibration=False,
    ):
        async with self.lock:
            now = now_ms()
            try:
                old, new, status, pulses, litres = await self.job(
                    self.archive.record,
                    now if t is None else t,
                    value,
                    now,
                    replace,
                    expected,
                    confirm_unusual,
                    use_for_calibration,
                )
            except UnusualReading as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unusual_reading",
                    translation_placeholders=err.values,
                ) from err
            except ValueError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key=str(err)
                ) from err
            self.draft = None
            await self.refresh()
            self.update_flow(now)
            self.publish()
            if self.view["calibration_status"] == "calibrated":
                persistent_notification.async_dismiss(
                    self.hass, "gwf_meter_calibration_reminder"
                )
            prefix = f"component.{DOMAIN}.issues.reading_{status}"
            message = self.notification_text[f"{prefix}.description"].format(
                old=f"{old:.6g}", new=f"{new:.6g}", pulses=pulses, litres=f"{litres:g}"
            )
            persistent_notification.async_create(
                self.hass,
                message,
                title=self.notification_text[f"{prefix}.title"],
                notification_id="gwf_meter_reading_result",
            )
        await self.export()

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
            self.publish()

        if when is not None and when < now_ms():
            await self.export()

    async def export(self):
        async with self.export_lock:
            if not self.active:
                return
            first = await self.job(self.archive.first_hour)
            if first is None:
                return
            end = now_ms() // HOUR * HOUR
            if not self.export_checked:
                cursor = await self.job(self.archive.export_cursor)
                if cursor is not None and cursor > first:
                    missing = await get_instance(self.hass).async_add_executor_job(
                        missing_ranges, self.hass, first, min(cursor, end)
                    )
                    await self.job(self.archive.repair_ranges, missing)
                self.export_checked = True
            while self.active:
                plan = await self.job(self.archive.export_batch, end)
                if plan is None:
                    break
                first, start, stop, revision, dirty = plan
                batch = await self.hour_batch(first, start, stop)
                await sync_batch(self.hass, batch)
                await self.job(
                    self.archive.acknowledge_export, start, stop, revision, dirty
                )

    async def hour_batch(self, first, start, stop):
        batch = await self.job(self.archive.hours, start, stop)
        if start == first:
            batch.insert(0, (first - HOUR, None, 0.0, 0.0))
        return batch

    async def review_statistics(self, repair=False):
        ranges = []
        differences = 0
        end = now_ms() // HOUR * HOUR
        async with self.export_lock:
            first = await self.job(self.archive.first_hour)
            for start in range(first if first is not None else end, end, 336 * HOUR):
                if not self.active:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="setup_required"
                    )
                stop = min(end, start + 336 * HOUR)
                batch = await self.hour_batch(first, start, stop)
                changed = await sync_batch(self.hass, batch, repair=repair)
                differences += len(changed)
                for hour in sorted(changed):
                    if ranges and ranges[-1][1] == hour:
                        ranges[-1][1] += HOUR
                    else:
                        ranges.append([hour, hour + HOUR])
        return {"different_hours": differences, "ranges_utc_ms": ranges}

    async def tick(self, _):
        async with self.lock:
            if self.active:
                await self.refresh()
                self.publish()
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
            confirm_unusual=call.data.get("confirm_unusual", False),
            use_for_calibration=call.data.get("use_for_calibration", False),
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
                vol.Optional("confirm_unusual", default=False): cv.boolean,
                vol.Optional("use_for_calibration", default=False): cv.boolean,
            }
        ),
    )

    async def review(call):
        return await meter().review_statistics(call.data["repair"])

    hass.services.async_register(
        DOMAIN,
        "review_statistics",
        review,
        supports_response=SupportsResponse.OPTIONAL,
        schema=vol.Schema({vol.Optional("repair", default=False): cv.boolean}),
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


async def async_setup_entry(hass, entry):
    meter = Meter(hass, entry)
    meter.notification_text = await async_get_translations(
        hass, hass.config.language, "issues", {DOMAIN}
    )
    await meter.job(meter.archive.init)
    first = now_ms()
    await meter.job(meter.archive.resume, first)
    hass.data[DOMAIN] = meter
    entry.runtime_data = meter

    registry = er.async_get(hass)
    unsubscribe = None
    selected = None
    previous_options = entry.options

    @callback
    def changed(event):
        if event.data["entity_id"] != meter.source:
            return
        state = event.data.get("new_state")
        t = int(event.time_fired.timestamp() * 1000)
        hass.async_create_task(meter.feed(t, state))

    @callback
    def bind_source():
        nonlocal selected, unsubscribe
        identity = entry.data.get("source_registry_id")
        registered = registry.async_get(identity or entry.data["source"])
        source = (
            registered.entity_id
            if registered
            else (None if identity else entry.data["source"])
        )
        if registered and (source != entry.data["source"] or identity != registered.id):
            hass.config_entries.async_update_entry(
                entry,
                data={
                    **entry.data,
                    "source": source,
                    "source_registry_id": registered.id,
                },
            )
        selected = (entry.data["source"], entry.data.get("source_registry_id"))
        if unsubscribe:
            unsubscribe()
        meter.source = source
        unsubscribe = (
            async_track_state_change_event(hass, source, changed) if source else None
        )

    @callback
    def registry_changed(event):
        data = event.data
        if (
            data.get("old_entity_id") != entry.data["source"]
            and data["entity_id"] != entry.data["source"]
        ):
            return
        if data["action"] == "update" and "old_entity_id" not in data:
            return
        bind_source()
        state = hass.states.get(meter.source) if meter.source else None
        hass.async_create_task(meter.feed(now_ms(), state))

    async def settings_changed(hass, updated):
        nonlocal previous_options
        if selected != (updated.data["source"], updated.data.get("source_registry_id")):
            hass.config_entries.async_schedule_reload(updated.entry_id)
            return
        if updated.options == previous_options:
            return
        alarm_changed = any(
            previous_options.get(key) != updated.options.get(key)
            for key in ("alarm_enabled", "alarm_duration_minutes")
        )
        previous_options = updated.options
        async with meter.lock:
            if meter.active and meter.view:
                meter.update_reading_reminder(dt_util.now())
                if alarm_changed:
                    meter.update_flow(now_ms())
                    if not meter.sustained:
                        persistent_notification.async_dismiss(
                            hass, "gwf_meter_continuous_water_use"
                        )
                meter.publish()

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, registry_changed)
    )
    entry.async_on_unload(lambda: unsubscribe() if unsubscribe else None)
    entry.async_on_unload(
        persistent_notification.async_register_callback(
            hass, meter.notification_changed
        )
    )
    bind_source()
    await meter.feed(now_ms(), hass.states.get(meter.source) if meter.source else None)
    entry.async_on_unload(entry.add_update_listener(settings_changed))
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
        await meter.export()

    entry.async_on_unload(async_at_started(hass, publish_after_start))
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    meter = entry.runtime_data
    async with meter.lock:
        meter.active = False
        meter.mobile.pending.clear()
        await meter.job(meter.archive.ingest, now_ms(), None)
    meter.open_reading_reminder = None
    persistent_notification.async_dismiss(hass, "gwf_meter_reading_reminder")
    hass.data.pop(DOMAIN, None)
    return True
