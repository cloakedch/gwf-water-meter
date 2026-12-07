from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo, Entity

from . import SIGNAL
from .const import DOMAIN


class MeterEntity(Entity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, entry, translation_key):
        self.meter = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{translation_key}"
        self._attr_translation_key = translation_key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="GWF Water Meter"
        )

    @property
    def suggested_object_id(self) -> str:
        """Use a stable English suffix independently of the translated name."""
        return {
            "reading_deviation_percent": "reading_deviation_percentage",
            "continuous_use": "continuous_water_use",
        }.get(self._attr_translation_key, self._attr_translation_key)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL, self.async_write_ha_state)
        )
