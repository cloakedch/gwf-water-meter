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
        await self.meter.record(value)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Save(entry, "speichern", "save_reading")])
