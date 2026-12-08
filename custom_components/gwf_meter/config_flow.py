from datetime import date, datetime, time
from uuid import uuid4

import probatio as vol
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_ALARM_MINUTES,
    DEFAULT_READING_INTERVAL_DAYS,
    DOMAIN,
    MAX_ALARM_MINUTES,
    MAX_READING_INTERVAL_DAYS,
)
from .energy_check import check_energy
from .mobile_alerts import ALERT_TYPES
from .model import MAX_PRICE, PACKET, reading_reminder_day


class GwfConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MeterOptions()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self._source_form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._source_form("reconfigure", user_input)

    async def _source_form(self, step, user_input):
        entry = self._get_reconfigure_entry() if step == "reconfigure" else None
        errors = {}
        if user_input is not None:
            state = self.hass.states.get(user_input["source"])
            if (
                state
                and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
                and not PACKET.fullmatch(state.state)
            ):
                errors["source"] = "invalid_source"
            else:
                source = user_input["source"]
                registered = er.async_get(self.hass).async_get(source)
                data = {
                    "source": source,
                    "source_registry_id": registered.id if registered else None,
                }
                if entry is not None:
                    old_id = entry.data.get("source_registry_id")
                    if old_id:
                        changed_reader = registered is None or old_id != registered.id
                    else:
                        changed_reader = source != entry.data["source"]
                    if changed_reader:
                        data["reader_generation"] = uuid4().hex
                    return self.async_update_and_abort(entry, data_updates=data)
                return self.async_create_entry(title="GWF Water Meter", data=data)
        return self.async_show_form(
            step_id=step,
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "source",
                        default=entry.data["source"] if entry else vol.UNDEFINED,
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="sensor", integration="esphome"
                        )
                    ),
                }
            ),
        )


def local_number(value, decimals):
    return "–" if value is None else f"{value:.{decimals}f}"


def row_text(row):
    when = dt_util.as_local(dt_util.utc_from_timestamp(row["t"] / 1000)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    if row["estimate"] is None:
        comparison = "≈ —"
    else:
        comparison = (
            f"≈ {local_number(row['estimate'], 4)} m³ · "
            f"{local_number(row['litres'], 2)} L · {local_number(row['percent'], 2)} %"
        )
    return f"{when} · {local_number(row['actual'], 4)} m³ · {comparison}"


class MeterOptions(config_entries.OptionsFlow):
    def __init__(self):
        self.pages = [None]
        self.selected = None

    @property
    def meter(self):
        return self.config_entry.runtime_data

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "journal",
                "tariff",
                "continuous_use_alarm",
                "reading_reminder",
                "mobile_alerts",
                "energy_check",
                "statistics_review",
            ],
        )

    async def async_step_mobile_alerts(self, user_input=None):
        options = self.config_entry.options
        if user_input is not None:
            return self.async_create_entry(title="", data={**options, **user_input})
        services = self.hass.services.async_services().get("notify", {})
        registered = {name for name in services if name.startswith("mobile_app_")}
        configured = {options.get(f"{kind}_phone", "none") for kind in ALERT_TYPES}
        phones = sorted(registered | (configured - {"none"}))
        choices = [
            selector.SelectOptionDict(
                value=name, label=name.removeprefix("mobile_app_").replace("_", " ")
            )
            for name in phones
        ]
        choices.insert(0, selector.SelectOptionDict(value="none", label="none"))
        return self.async_show_form(
            step_id="mobile_alerts",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        f"{kind}_phone", default=options.get(f"{kind}_phone", "none")
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices, translation_key="phones"
                        )
                    )
                    for kind in ALERT_TYPES
                }
            ),
        )

    async def async_step_energy_check(self, user_input=None):
        if user_input is not None:
            return await self.async_step_init()
        findings = await check_energy(self.hass, self.meter)
        language = self.context.get("language", self.hass.config.language)
        strings = await async_get_translations(
            self.hass, language, "selector", {DOMAIN}
        )
        prefix = f"component.{DOMAIN}.selector.energy_findings.options."
        report = "\n\n".join(strings[prefix + key] for key in findings)
        return self.async_show_form(
            step_id="energy_check",
            data_schema=vol.Schema({}),
            description_placeholders={"report": report},
        )

    async def async_step_statistics_review(self, user_input=None):
        if user_input is not None:
            if not user_input.get("repair"):
                return await self.async_step_init()
            result = await self.meter.review_statistics(repair=True)
            return self.async_abort(
                reason="statistics_repaired",
                description_placeholders={"count": str(result["different_hours"])},
            )
        result = await self.meter.review_statistics()
        ranges = []
        for start, stop in result["ranges_utc_ms"][:10]:
            local = [
                dt_util.as_local(dt_util.utc_from_timestamp(t / 1000)).isoformat(
                    timespec="minutes"
                )
                for t in (start, stop)
            ]
            ranges.append(" – ".join(local))
        if len(result["ranges_utc_ms"]) > 10:
            ranges.append("…")
        fields = (
            {vol.Optional("repair", default=False): selector.BooleanSelector()}
            if ranges
            else {}
        )
        return self.async_show_form(
            step_id="statistics_review",
            data_schema=vol.Schema(fields),
            description_placeholders={
                "count": str(result["different_hours"]),
                "ranges": "\n\n".join(ranges),
            },
        )

    async def async_step_reading_reminder(self, user_input=None):
        options = self.config_entry.options
        errors = {}
        if user_input is not None:
            days = user_input["reading_interval_days"]
            if days.is_integer() and 1 <= days <= MAX_READING_INTERVAL_DAYS:
                updated = {**options, **user_input, "reading_interval_days": int(days)}
                if user_input["reading_reminder_enabled"] and not options.get(
                    "reading_reminder_enabled", True
                ):
                    # Do not replay reminders from the period spent disabled.
                    updated["reading_reminder_resume_after"] = reading_reminder_day(
                        dt_util.now()
                    ).isoformat()
                return self.async_create_entry(title="", data=updated)
            errors["reading_interval_days"] = "invalid_reading_interval"
        return self.async_show_form(
            step_id="reading_reminder",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "reading_reminder_enabled",
                        default=options.get("reading_reminder_enabled", True),
                    ): selector.BooleanSelector(),
                    vol.Required(
                        "reading_interval_days",
                        default=options.get(
                            "reading_interval_days", DEFAULT_READING_INTERVAL_DAYS
                        ),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1,
                            max=MAX_READING_INTERVAL_DAYS,
                            step=1,
                            unit_of_measurement="d",
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
        )

    async def async_step_continuous_use_alarm(self, user_input=None):
        options = self.config_entry.options
        errors = {}
        if user_input is not None:
            minutes = user_input["alarm_duration_minutes"]
            if minutes.is_integer() and 1 <= minutes <= MAX_ALARM_MINUTES:
                return self.async_create_entry(
                    title="",
                    data={
                        **options,
                        **user_input,
                        "alarm_duration_minutes": int(minutes),
                    },
                )
            errors["alarm_duration_minutes"] = "invalid_duration"
        return self.async_show_form(
            step_id="continuous_use_alarm",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "alarm_enabled", default=options.get("alarm_enabled", True)
                    ): selector.BooleanSelector(),
                    vol.Required(
                        "alarm_duration_minutes",
                        default=options.get(
                            "alarm_duration_minutes", DEFAULT_ALARM_MINUTES
                        ),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1,
                            max=MAX_ALARM_MINUTES,
                            step=1,
                            unit_of_measurement="min",
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
        )

    async def async_step_journal(self, user_input=None):
        rows = await self.meter.job(self.meter.archive.journal, self.pages[-1], 21)
        if not rows:
            return self.async_abort(reason="empty_journal")
        if user_input is not None:
            key = user_input["row"]
            if key == "older" and len(rows) > 20:
                self.pages.append(rows[19]["t"])
                return await self.async_step_journal()
            if key == "newer" and len(self.pages) > 1:
                self.pages.pop()
                return await self.async_step_journal()
            self.selected = next(
                (row for row in rows[:20] if str(row["t"]) == key), None
            )
            if self.selected is not None:
                return await self.async_step_correct_reading()
        options = [
            selector.SelectOptionDict(value=str(r["t"]), label=row_text(r))
            for r in rows[:20]
        ]
        if len(rows) > 20:
            options.append(selector.SelectOptionDict(value="older", label="◀"))
        if len(self.pages) > 1:
            options.append(selector.SelectOptionDict(value="newer", label="▶"))
        return self.async_show_form(
            step_id="journal",
            data_schema=vol.Schema(
                {
                    vol.Required("row"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            translation_key="journal",
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_correct_reading(self, user_input=None):
        errors, detail = {}, row_text(self.selected)
        if user_input is not None:
            try:
                await self.meter.record(
                    user_input["reading"],
                    self.selected["t"],
                    True,
                    self.selected["actual"],
                    confirm_unusual=user_input.get("confirm_unusual", False),
                    use_for_calibration=user_input.get("use_for_calibration", False),
                )
            except ServiceValidationError as err:
                if err.translation_key == "unusual_reading":
                    self.reading_warning = err.translation_placeholders
                    self.proposed_reading = dict(user_input)
                    return await self.async_step_confirm_correction()
                errors["base"] = err.translation_key or "failed"
            else:
                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )
        return self.async_show_form(
            step_id="correct_reading",
            errors=errors,
            description_placeholders={"info": detail},
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        "use_for_calibration", default=False
                    ): selector.BooleanSelector(),
                    vol.Required(
                        "reading", default=self.selected["actual"]
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=999999.99999,
                            step="any",
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="m³",
                        )
                    ),
                }
            ),
        )

    async def async_step_confirm_correction(self, user_input=None):
        if user_input is not None:
            if not user_input["confirm"]:
                return await self.async_step_correct_reading()
            return await self.async_step_correct_reading(
                {**self.proposed_reading, "confirm_unusual": True}
            )
        return self.async_show_form(
            step_id="confirm_correction",
            description_placeholders=self.reading_warning,
            data_schema=vol.Schema(
                {vol.Required("confirm", default=False): selector.BooleanSelector()}
            ),
        )

    async def async_step_tariff(self, user_input=None):
        if user_input is not None:
            day = date.fromisoformat(str(user_input["date"]))
            local = datetime.combine(day, time.min, dt_util.DEFAULT_TIME_ZONE)
            await self.meter.set_price(
                user_input["price"], int(local.timestamp() * 1000)
            )
            return self.async_create_entry(
                title="", data=dict(self.config_entry.options)
            )
        return self.async_show_form(
            step_id="tariff",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "date", default=dt_util.now().date().isoformat()
                    ): selector.DateSelector(),
                    vol.Required(
                        "price", default=self.meter.view["price"]
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=MAX_PRICE,
                            step=0.01,
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="CHF/m³",
                        )
                    ),
                }
            ),
        )
