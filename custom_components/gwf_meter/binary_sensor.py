from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import MeterEntity


class ContinuousUse(MeterEntity, BinarySensorEntity):
    _attr_icon = "mdi:water-alert"

    @property
    def is_on(self):
        return self.meter.sustained


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ContinuousUse(entry, "dauerverbrauch", "continuous_use")])
