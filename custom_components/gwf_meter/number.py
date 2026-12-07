from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import SIGNAL
from .entity import MeterEntity
from .model import MAX_PRICE


class Input(MeterEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = "m³"
    _attr_native_min_value = 0
    _attr_native_max_value = 999999.99999
    _attr_native_step = 0.00001

    @property
    def native_value(self):
        return self.meter.draft

    async def async_set_native_value(self, value):
        if value != self.meter.draft:
            self.meter.reading_confirmation = None
        self.meter.draft = value
        async_dispatcher_send(self.hass, SIGNAL)


class WaterPrice(MeterEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = "CHF/m³"
    _attr_native_min_value = 0
    _attr_native_max_value = MAX_PRICE
    _attr_native_step = 0.01
    _attr_icon = "mdi:cash"

    @property
    def native_value(self):
        return self.meter.view["price"]

    async def async_set_native_value(self, value):
        await self.meter.set_price(value)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            Input(entry, "enter_meter_reading"),
            WaterPrice(entry, "water_tariff"),
        ]
    )
