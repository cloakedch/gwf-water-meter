from datetime import date, datetime, time

import probatio as vol
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .model import MAX_PRICE, PACKET


class GwfConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MeterOptions()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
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
                return self.async_create_entry(title="GWF Water Meter", data=user_input)
        return self.async_show_form(
            step_id="user",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("source"): selector.EntitySelector(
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
        return self.async_show_menu(step_id="init", menu_options=["protokoll", "tarif"])

    async def async_step_protokoll(self, user_input=None):
        rows = await self.meter.job(self.meter.archive.journal, self.pages[-1], 21)
        if not rows:
            return self.async_abort(reason="empty_journal")
        if user_input is not None:
            key = user_input["zeile"]
            if key == "older" and len(rows) > 20:
                self.pages.append(rows[19]["t"])
                return await self.async_step_protokoll()
            if key == "newer" and len(self.pages) > 1:
                self.pages.pop()
                return await self.async_step_protokoll()
            self.selected = next(
                (row for row in rows[:20] if str(row["t"]) == key), None
            )
            if self.selected is not None:
                return await self.async_step_korrigieren()
        options = [
            selector.SelectOptionDict(value=str(r["t"]), label=row_text(r))
            for r in rows[:20]
        ]
        if len(rows) > 20:
            options.append(selector.SelectOptionDict(value="older", label="◀"))
        if len(self.pages) > 1:
            options.append(selector.SelectOptionDict(value="newer", label="▶"))
        return self.async_show_form(
            step_id="protokoll",
            data_schema=vol.Schema(
                {
                    vol.Required("zeile"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            translation_key="journal",
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_korrigieren(self, user_input=None):
        errors, detail = {}, row_text(self.selected)
        if user_input is not None:
            try:
                await self.meter.record(
                    user_input["stand"],
                    self.selected["t"],
                    True,
                    self.selected["actual"],
                )
            except ServiceValidationError as err:
                errors["base"] = err.translation_key or "failed"
            else:
                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )
        return self.async_show_form(
            step_id="korrigieren",
            errors=errors,
            description_placeholders={"info": detail},
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "stand", default=self.selected["actual"]
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=999999.99999,
                            step="any",
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="m³",
                        )
                    )
                }
            ),
        )

    async def async_step_tarif(self, user_input=None):
        if user_input is not None:
            day = date.fromisoformat(str(user_input["datum"]))
            local = datetime.combine(day, time.min, dt_util.DEFAULT_TIME_ZONE)
            await self.meter.set_price(
                user_input["preis"], int(local.timestamp() * 1000)
            )
            return self.async_create_entry(
                title="", data=dict(self.config_entry.options)
            )
        return self.async_show_form(
            step_id="tarif",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "datum", default=dt_util.now().date().isoformat()
                    ): selector.DateSelector(),
                    vol.Required(
                        "preis", default=self.meter.view["price"]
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
