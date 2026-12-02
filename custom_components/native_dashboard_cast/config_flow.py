"""Configure global defaults and a list of views per Cast display."""

import probatio as pro
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from .model import DOMAIN, LEVELS
from .settings import (
    CAST_GROUPS,
    CAST_PLAYER,
    ENTITY,
    GLOBAL_FIELDS,
    NUMBER,
    TIME,
    VIEW_SCHEMA,
    device_ip,
)

GLOBAL_FORM = pro.Schema(
    {
        pro.Required("interval", default=45): int,
        pro.Required("start", default="00:00:00"): TIME,
        pro.Required("end", default="00:00:00"): TIME,
        pro.Optional("gate"): ENTITY,
        pro.Optional("gate_state"): str,
        pro.Required("notifications", default=True): bool,
        pro.Required("logging_level", default="warning"): pro.In(LEVELS),
    }
)
VIEW_FORM = pro.Schema(
    {
        pro.Required("page_url"): str,
        pro.Optional("start"): TIME,
        pro.Optional("end"): TIME,
        pro.Optional("gate"): ENTITY,
        pro.Optional("gate_state"): str,
        pro.Optional("volume"): NUMBER,
        pro.Optional("speaker_groups"): CAST_GROUPS,
    }
)


class NativeCastConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Choose a Cast entity or configure settings shared by all displays."""

    VERSION = 3

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(
            step_id="user", menu_options=["display", "defaults"]
        )

    async def async_step_defaults(self, user_input=None):
        await self.async_set_unique_id("defaults")
        self._abort_if_unique_id_configured()
        return defaults_form(self, "defaults", user_input)

    async def async_step_display(self, user_input=None):
        errors = {}
        if user_input is not None:
            registry = er.async_get(self.hass)
            entry = registry.async_get(user_input["entity_id"])
            if entry is not None and entry.platform == "cast":
                await self.async_set_unique_id(entry.id)
                self._abort_if_unique_id_configured()
                if any(
                    existing.data.get("entity_id") == entry.entity_id
                    for existing in self._async_current_entries()
                ):
                    return self.async_abort(reason="already_configured")
                try:
                    address = (
                        device_ip(user_input["device_ip"])
                        if user_input.get("device_ip")
                        else None
                    )
                except vol.Invalid:
                    errors["device_ip"] = "invalid_ip"
                else:
                    self._display = dict(user_input, registry_id=entry.id)
                    if address:
                        self._display["device_ip"] = address
                    return await self.async_step_view()
            else:
                errors["entity_id"] = "not_cast"
        return self.async_show_form(
            step_id="display",
            data_schema=pro.Schema(
                {
                    pro.Required("entity_id"): CAST_PLAYER,
                    pro.Optional("name"): str,
                    pro.Optional("device_ip"): str,
                }
            ),
            errors=errors,
        )

    async def async_step_view(self, user_input=None):
        def save(view):
            player = self._display["entity_id"]
            state = self.hass.states.get(player)
            title = self._display.get("name") or (state.name if state else player)
            return self.async_create_entry(
                title=title, data=dict(self._display, views=[view])
            )

        return view_form(self, "view", user_input, {}, save)

    async def async_step_import(self, user_input):
        registry = er.async_get(self.hass)
        entry = registry.async_get(user_input["entity_id"])
        if entry is not None and entry.platform != "cast":
            return self.async_abort(reason="not_cast")
        unique_id = entry.id if entry else user_input["entity_id"]
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()
        if any(
            existing.data.get("entity_id") == user_input["entity_id"]
            for existing in self._async_current_entries()
        ):
            return self.async_abort(reason="already_configured")
        data = dict(user_input)
        if entry:
            data["registry_id"] = entry.id
        return self.async_create_entry(
            title=data.get("name") or data["entity_id"], data=data
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return NativeCastOptionsFlow()


class NativeCastOptionsFlow(config_entries.OptionsFlow):
    """Edit or add scheduled views without recreating the display."""

    @property
    def views(self):
        return self.config_entry.options.get(
            "views", self.config_entry.data.get("views", [])
        )

    async def async_step_init(self, user_input=None):
        if self.config_entry.unique_id == "defaults":
            previous = self.config_entry.options or self.config_entry.data
            return defaults_form(self, "init", user_input, previous)
        if not self.views:
            return await self.async_step_add_view()
        return self.async_show_menu(
            step_id="init",
            menu_options=["add_view", "edit_view", "remove_view", "device"],
        )

    def _save(self, views):
        return self.async_create_entry(
            title="", data={**self.config_entry.options, "views": views}
        )

    async def async_step_device(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                address = (
                    device_ip(user_input["device_ip"])
                    if user_input.get("device_ip")
                    else ""
                )
            except vol.Invalid:
                errors["device_ip"] = "invalid_ip"
            else:
                return self.async_create_entry(
                    title="", data={**self.config_entry.options, "device_ip": address}
                )
        previous = self.config_entry.options.get(
            "device_ip", self.config_entry.data.get("device_ip")
        )
        schema = self.add_suggested_values_to_schema(
            pro.Schema({pro.Optional("device_ip"): str}),
            user_input or {"device_ip": previous or ""},
        )
        return self.async_show_form(step_id="device", data_schema=schema, errors=errors)

    async def async_step_add_view(self, user_input=None):
        return view_form(
            self,
            "add_view",
            user_input,
            {},
            lambda view: self._save([*self.views, view]),
        )

    async def async_step_edit_view(self, user_input=None):
        if user_input is not None:
            self._index = int(user_input["view"])
            return await self.async_step_edit_settings()
        return self._select_view("edit_view")

    async def async_step_edit_settings(self, user_input=None):
        def save(view):
            updated = list(self.views)
            updated[self._index] = view
            return self._save(updated)

        return view_form(
            self, "edit_settings", user_input, self.views[self._index], save
        )

    async def async_step_remove_view(self, user_input=None):
        if len(self.views) < 2:
            return self.async_abort(reason="last_view")
        if user_input is not None:
            index = int(user_input["view"])
            return self._save([view for i, view in enumerate(self.views) if i != index])
        return self._select_view("remove_view")

    def _select_view(self, step):
        choices = {
            str(index): f"{index + 1}. {view['page_url']}"
            for index, view in enumerate(self.views)
        }
        return self.async_show_form(
            step_id=step,
            data_schema=pro.Schema({pro.Required("view"): pro.In(choices)}),
        )


def defaults_form(flow, step, user_input, previous=None):
    """Show or validate global settings."""
    errors = {}
    if user_input is not None:
        try:
            settings = vol.Schema(GLOBAL_FIELDS)(user_input)
        except vol.Invalid:
            errors["base"] = "invalid_defaults"
        else:
            return flow.async_create_entry(title="Global settings", data=settings)
    schema = flow.add_suggested_values_to_schema(
        GLOBAL_FORM, user_input or previous or {}
    )
    return flow.async_show_form(step_id=step, data_schema=schema, errors=errors)


def view_form(flow, step, user_input, previous, save):
    """Show or validate a single Lovelace view."""
    errors = {}
    if user_input is not None:
        try:
            view = VIEW_SCHEMA(user_input)
        except vol.Invalid:
            errors["base"] = "invalid_view"
        else:
            return save(view)
    schema = flow.add_suggested_values_to_schema(VIEW_FORM, user_input or previous)
    return flow.async_show_form(step_id=step, data_schema=schema, errors=errors)
