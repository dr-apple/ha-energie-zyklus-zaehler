"""Config flow: either pick a real energy sensor, or describe a constant
load to simulate (a device with no power measurement that just draws a
known, steady wattage). Which cycles get tracked is a live switch on
the device page afterward either way -- not a one-time setup choice.
"""
from __future__ import annotations

from datetime import timedelta
from functools import partial

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.history import state_changes_during_period
from homeassistant.helpers import selector

from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ENABLE_ENTITY,
    CONF_LEARNED_FROM,
    CONF_MODE,
    CONF_OFF_MINUTES,
    CONF_ON_MINUTES,
    CONF_SOURCE,
    CONF_WATTS,
    DOMAIN,
    MODE_CYCLE,
    MODE_SENSOR,
    MODE_SIMULATE,
    SIMULATED_MODES,
)
from .learn import derive_cycle


class EnergieZyklusZaehlerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    _learned: dict | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> config_entries.OptionsFlow:
        return EnergieZyklusZaehlerOptionsFlow()

    async def async_step_user(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        return self.async_show_menu(
            step_id="user", menu_options=["sensor", "simulate", "cycle", "learn"]
        )

    async def async_step_sensor(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            source = user_input[CONF_SOURCE]
            await self.async_set_unique_id(source)
            self._abort_if_unique_id_configured()

            name = (user_input.get("name") or "").strip()
            if not name:
                state = self.hass.states.get(source)
                name = state.attributes.get("friendly_name", source) if state else source

            return self.async_create_entry(
                title=name, data={CONF_MODE: MODE_SENSOR, CONF_SOURCE: source}
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_SOURCE): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="energy")
                ),
                vol.Optional("name"): str,
            }
        )
        return self.async_show_form(step_id="sensor", data_schema=schema, errors=errors)

    async def async_step_simulate(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input["name"].strip()
            watts = user_input[CONF_WATTS]
            if not name:
                errors["name"] = "required"
            else:
                data = {CONF_MODE: MODE_SIMULATE, CONF_WATTS: watts}
                if user_input.get(CONF_ENABLE_ENTITY):
                    data[CONF_ENABLE_ENTITY] = user_input[CONF_ENABLE_ENTITY]
                return self.async_create_entry(title=name, data=data)

        schema = vol.Schema(
            {
                vol.Required("name"): str,
                vol.Required(CONF_WATTS): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=20000, step=1, unit_of_measurement="W")
                ),
                vol.Optional(CONF_ENABLE_ENTITY): selector.EntitySelector(),
            }
        )
        return self.async_show_form(step_id="simulate", data_schema=schema, errors=errors)

    async def async_step_cycle(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        """A load that runs for a while and then pauses, repeatedly -- e.g. a
        fridge's compressor: `watts` while running, 0 W during the pause."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input["name"].strip()
            if not name:
                errors["name"] = "required"
            else:
                data = {
                    CONF_MODE: MODE_CYCLE,
                    CONF_WATTS: user_input[CONF_WATTS],
                    CONF_ON_MINUTES: user_input[CONF_ON_MINUTES],
                    CONF_OFF_MINUTES: user_input[CONF_OFF_MINUTES],
                }
                if user_input.get(CONF_ENABLE_ENTITY):
                    data[CONF_ENABLE_ENTITY] = user_input[CONF_ENABLE_ENTITY]
                return self.async_create_entry(title=name, data=data)

        minutes = selector.NumberSelector(
            selector.NumberSelectorConfig(min=1, max=1440, step=0.5, unit_of_measurement="min")
        )
        schema = vol.Schema(
            {
                vol.Required("name"): str,
                vol.Required(CONF_WATTS, default=100): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=20000, step=1, unit_of_measurement="W")
                ),
                vol.Required(CONF_ON_MINUTES, default=20): minutes,
                vol.Required(CONF_OFF_MINUTES, default=40): minutes,
                vol.Optional(CONF_ENABLE_ENTITY): selector.EntitySelector(),
            }
        )
        return self.async_show_form(step_id="cycle", data_schema=schema, errors=errors)

    async def async_step_learn(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        """Derive a cycling load from the recorded history of a power-metered
        plug that has been sitting on the device for a while (e.g. 24 h)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input["name"].strip()
            if not name:
                errors["name"] = "required"
            else:
                source = user_input[CONF_SOURCE]
                samples, end = await self._load_samples(source, user_input["hours"])
                learned = derive_cycle(samples, end, user_input["threshold"])
                if learned is None:
                    errors["base"] = "keine_zyklen"
                else:
                    self._learned = {**learned, "name": name, "source": source}
                    return await self.async_step_learn_confirm()

        schema = vol.Schema(
            {
                vol.Required("name"): str,
                vol.Required(CONF_SOURCE): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="power")
                ),
                vol.Required("hours", default=24): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=1, max=168, step=1, unit_of_measurement="h")
                ),
                vol.Required("threshold", default=5): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=1000, step=1, unit_of_measurement="W")
                ),
            }
        )
        return self.async_show_form(step_id="learn", data_schema=schema, errors=errors)

    async def async_step_learn_confirm(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        """Show what was derived and create the simulated device on confirm."""
        learned = self._learned
        if user_input is not None:
            data = {
                CONF_MODE: MODE_CYCLE,
                CONF_WATTS: learned["watts"],
                CONF_ON_MINUTES: learned["on_minutes"],
                CONF_OFF_MINUTES: learned["off_minutes"],
                CONF_LEARNED_FROM: learned["source"],
            }
            return self.async_create_entry(title=learned["name"], data=data)

        return self.async_show_form(
            step_id="learn_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "cycles": str(learned["cycles"]),
                "source": learned["source"],
                "watts": str(learned["watts"]),
                "on_minutes": str(learned["on_minutes"]),
                "off_minutes": str(learned["off_minutes"]),
            },
        )

    async def _load_samples(self, source: str, hours: int) -> tuple[list[tuple[float, float]], float]:
        """(epoch, watts) pairs of the source's recorded history, plus the window end."""
        end = dt_util.utcnow()
        start = end - timedelta(hours=hours)
        states_by_entity = await get_instance(self.hass).async_add_executor_job(
            partial(
                state_changes_during_period,
                self.hass,
                start,
                end,
                source,
                include_start_time_state=True,
                no_attributes=True,
            )
        )
        samples: list[tuple[float, float]] = []
        for state in states_by_entity.get(source, []):
            try:
                watts = float(state.state)
            except (TypeError, ValueError):
                continue  # unknown / unavailable readings are skipped
            samples.append((state.last_changed.timestamp(), watts))
        samples.sort()
        return samples, end.timestamp()


class EnergieZyklusZaehlerOptionsFlow(config_entries.OptionsFlow):
    """Change (or clear) the gate entity -- and, for a cycling load, its
    run and pause lengths -- later on."""

    async def async_step_init(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        entry = self.config_entry
        mode = entry.data.get(CONF_MODE)
        if mode not in SIMULATED_MODES:
            return self.async_abort(reason="nur_simulation")

        if user_input is not None:
            new_data = dict(entry.data)
            gate = user_input.get(CONF_ENABLE_ENTITY)
            if gate:
                new_data[CONF_ENABLE_ENTITY] = gate
            else:
                new_data.pop(CONF_ENABLE_ENTITY, None)
            if mode == MODE_CYCLE:
                new_data[CONF_ON_MINUTES] = user_input[CONF_ON_MINUTES]
                new_data[CONF_OFF_MINUTES] = user_input[CONF_OFF_MINUTES]
            self.hass.config_entries.async_update_entry(entry, data=new_data)
            return self.async_create_entry(data=dict(entry.options))

        fields: dict = {vol.Optional(CONF_ENABLE_ENTITY): selector.EntitySelector()}
        suggested: dict = {CONF_ENABLE_ENTITY: entry.data.get(CONF_ENABLE_ENTITY)}
        if mode == MODE_CYCLE:
            minutes = selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=1440, step=0.5, unit_of_measurement="min")
            )
            fields[vol.Required(CONF_ON_MINUTES)] = minutes
            fields[vol.Required(CONF_OFF_MINUTES)] = minutes
            suggested[CONF_ON_MINUTES] = entry.data.get(CONF_ON_MINUTES, 20)
            suggested[CONF_OFF_MINUTES] = entry.data.get(CONF_OFF_MINUTES, 40)
        schema = self.add_suggested_values_to_schema(vol.Schema(fields), suggested)
        return self.async_show_form(step_id="init", data_schema=schema)
