"""Deliver translated alerts to the selected Companion app and to automations."""

import logging
from time import monotonic

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)
ALERT_TYPES = ("reading_reminder", "continuous_use")


class MobileAlerts:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.pending = {}
        self.running = set()
        self.retry_after = {}

    @callback
    def issue(self, kind, title, message, due=None):
        registry = er.async_get(self.hass)
        entities = er.async_entries_for_config_entry(registry, self.entry.entry_id)
        device = next((e.device_id for e in entities if e.device_id), None)
        path = (
            f"/config/devices/device/{device}"
            if device
            else "/config/integrations/integration/gwf_meter"
        )
        payload = {"kind": kind, "title": title, "message": message, "url": path}
        event_key = (
            "reading_event_date"
            if kind == "reading_reminder"
            else "continuous_event_start"
        )
        push_key = (
            "reading_push_date"
            if kind == "reading_reminder"
            else "continuous_push_start"
        )
        if due is None or self.entry.data.get(event_key) != due:
            self.hass.bus.async_fire("gwf_meter_alert", payload)
            if due is not None:
                self.hass.config_entries.async_update_entry(
                    self.entry, data={**self.entry.data, event_key: due}
                )
        if due is None or self.entry.data.get(push_key) != due:
            self.pending[kind] = (payload, due)
            self.retry_after.pop(kind, None)
            self.retry()

    @callback
    def retry(self):
        for kind in tuple(self.pending):
            service = self.entry.options.get(f"{kind}_phone", "none")
            if service == "none":
                self.pending.pop(kind)
                continue
            if (
                kind not in self.running
                and monotonic() >= self.retry_after.get(kind, 0)
                and service.startswith("mobile_app_")
                and self.hass.services.has_service("notify", service)
            ):
                self.running.add(kind)
                self.hass.async_create_task(
                    self._deliver(kind, service, self.pending[kind])
                )

    async def _deliver(self, kind, service, item):
        payload, due = item
        try:
            if (
                self.pending.get(kind) != item
                or self.entry.options.get(f"{kind}_phone") != service
            ):
                return
            await self.hass.services.async_call(
                "notify",
                service,
                {
                    "title": payload["title"],
                    "message": payload["message"],
                    "data": {
                        "url": payload["url"],
                        "clickAction": payload["url"],
                        "tag": f"gwf_meter_{kind}",
                    },
                },
                blocking=True,
            )
            if due is not None:
                push_key = (
                    "reading_push_date"
                    if kind == "reading_reminder"
                    else "continuous_push_start"
                )
                self.hass.config_entries.async_update_entry(
                    self.entry, data={**self.entry.data, push_key: due}
                )
            if self.pending.get(kind) == item:
                self.pending.pop(kind)
        except HomeAssistantError as err:
            _LOGGER.warning("Mobile water notification failed: %s", err)
            self.retry_after[kind] = monotonic() + 300
        finally:
            self.running.discard(kind)
