from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfVolumeFlowRate

from .entity import MeterEntity
from .model import deviation


class ReadingSensor(MeterEntity, SensorEntity):
    def __init__(self, entry, key, translation_key, unit):
        super().__init__(entry, translation_key)
        self.key = key
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self):
        v = self.meter.view.get(self.key)
        return round(v, 6) if v is not None else None

    @property
    def extra_state_attributes(self):
        return self.meter.view if self.key == "volume" else {}

    @property
    def available(self):
        return self.key != "volume" or self.meter.view.get("online", False)


class CalibrationStatus(MeterEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "awaiting_first_reading",
        "using_initial_factor",
        "second_reading_due",
        "calibrated",
    ]

    @property
    def native_value(self):
        return self.meter.view["calibration_status"]

    @property
    def extra_state_attributes(self):
        view = self.meter.view
        return {
            "next_reading_reminder": self.meter.next_reading_reminder,
            "reference_litres": view["reference_litres"],
            "reference_pulses": view["reference_pulses"],
            "pulses_per_litre": round(view["factor"], 6),
        }


class FlowSensor(MeterEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.VOLUME_FLOW_RATE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfVolumeFlowRate.LITERS_PER_MINUTE
    _attr_suggested_unit_of_measurement = UnitOfVolumeFlowRate.LITERS_PER_MINUTE
    _attr_suggested_display_precision = 2

    @property
    def native_value(self):
        return self.meter.flow_rate


class Preview(MeterEntity, SensorEntity):
    index = 0
    _attr_native_unit_of_measurement = "L"
    _attr_icon = "mdi:compare-horizontal"

    def comparison(self):
        view = self.meter.view
        return deviation(
            view.get("volume") if view.get("online") else None,
            view.get("last_reading_m3"),
            self.meter.draft,
        )

    @property
    def native_value(self):
        return self.comparison()[self.index]

    @property
    def extra_state_attributes(self):
        return {"deviation_percent": self.comparison()[1]}


class PercentPreview(Preview):
    index = 1
    _attr_native_unit_of_measurement = "%"


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            CalibrationStatus(entry, "calibration_status"),
            ReadingSensor(entry, "volume", "meter_reading", "m³"),
            Preview(entry, "reading_deviation"),
            PercentPreview(entry, "reading_deviation_percent"),
            FlowSensor(entry, "water_flow"),
            ReadingSensor(entry, "factor", "calibration_factor", "pulses/L"),
        ]
    )
