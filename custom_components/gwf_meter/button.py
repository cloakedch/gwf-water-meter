from time import monotonic

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN
from .entity import MeterEntity


class Save(MeterEntity, ButtonEntity):
    async def async_press(self):
        value = self.meter.draft
        if value is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="enter_reading"
            )
        reading_key = (
            value,
            self.meter.view.get("last_reading_ms"),
            self.meter.view.get("last_reading_m3"),
        )
        pending = self.meter.reading_confirmation
        confirmed = (
            pending is not None
            and pending[0] == reading_key
            and pending[1] >= monotonic()
        )
        self.meter.reading_confirmation = None
        try:
            await self.meter.record(value, confirm_unusual=confirmed)
        except ServiceValidationError as err:
            if err.translation_key != "unusual_reading":
                raise
            self.meter.reading_confirmation = (reading_key, monotonic() + 120)
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="confirm_button",
                translation_placeholders=err.translation_placeholders,
            ) from err


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Save(entry, "save_reading")])
