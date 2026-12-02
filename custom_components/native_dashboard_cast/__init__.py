"""Keep web pages on Google Cast displays with catt."""

import logging
from dataclasses import dataclass, field

import voluptuous as vol
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType

from .model import DOMAIN, LEVELS, Defaults
from .monitor import Display
from .settings import DISPLAY_SCHEMA, GLOBAL_FIELDS, INTERVAL, MEDIA_PLAYER, time_string

PLATFORMS = [Platform.SENSOR]
_LOGGER = logging.getLogger(__package__)
CONFIG_SCHEMA = vol.Schema(
    {
        vol.Optional(DOMAIN): vol.Schema(
            {
                **GLOBAL_FIELDS,
                vol.Optional("displays", default=list): [DISPLAY_SCHEMA],
            }
        ),
    },
    extra=vol.ALLOW_EXTRA,
)


@dataclass
class Runtime:
    """Shared defaults, live displays and runtime overrides."""

    yaml_settings: dict
    defaults: Defaults = field(default_factory=Defaults)
    displays: dict[str, Display] = field(default_factory=dict)
    paused: set[str] = field(default_factory=set)
    reloading: dict[str, Display] = field(default_factory=dict)
    overrides: dict = field(default_factory=dict)

    def apply_settings(self, settings: dict) -> None:
        values = {**self.yaml_settings, **settings, **self.overrides}
        baseline = Defaults()
        for key in vars(baseline):
            setattr(self.defaults, key, values.get(key, getattr(baseline, key)))
        _LOGGER.setLevel(values.get("logging_level", "warning").upper())
        for display in self.displays.values():
            display.wake()


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    data = config.get(DOMAIN, {})
    runtime = Runtime(data)
    hass.data[DOMAIN] = runtime
    runtime.apply_settings({})
    register_actions(hass, runtime)
    for display in data.get("displays", []):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_IMPORT}, data=display
            )
        )
    return True


def register_actions(hass: HomeAssistant, runtime: Runtime) -> None:
    target_schema = vol.Schema({vol.Optional("entity_id"): MEDIA_PLAYER})

    async def pause_or_resume(call: ServiceCall) -> None:
        entity_id = call.data.get("entity_id")
        displays = [
            (entry_id, display)
            for entry_id, display in runtime.displays.items()
            if entity_id is None or display.entity_id == entity_id
        ]
        if entity_id and not displays:
            raise ServiceValidationError(f"No configured display for {entity_id}")
        paused = call.service == "stop_casting"
        for entry_id, display in displays:
            if paused:
                runtime.paused.add(entry_id)
            else:
                runtime.paused.discard(entry_id)
            await display.set_paused(paused)

    settings_actions = {
        "set_cast_delay": ("interval", "delay", INTERVAL),
        "set_start_time": ("start", "time", time_string),
        "set_end_time": ("end", "time", time_string),
        "set_logging_level": ("logging_level", "level", vol.In(LEVELS)),
    }

    async def update_settings(call: ServiceCall) -> None:
        key, argument, _validator = settings_actions[call.service]
        runtime.overrides[key] = call.data[argument]
        settings_entry = next(
            (
                entry
                for entry in hass.config_entries.async_loaded_entries(DOMAIN)
                if entry.unique_id == "defaults"
            ),
            None,
        )
        settings = (
            (settings_entry.options or settings_entry.data) if settings_entry else {}
        )
        runtime.apply_settings(settings)

    for action in ("stop_casting", "resume_casting"):
        async_register_admin_service(
            hass, DOMAIN, action, pause_or_resume, target_schema
        )
    for action, (_key, argument, validator) in settings_actions.items():
        async_register_admin_service(
            hass,
            DOMAIN,
            action,
            update_settings,
            vol.Schema({vol.Required(argument): validator}),
        )


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Keep webpage URLs from v2 and retire old Lovelace paths."""
    if entry.version not in (1, 2):
        return entry.version == 3
    data = dict(entry.data)
    options = dict(entry.options)
    if entry.unique_id != "defaults":
        if entry.version == 1:
            data["legacy_lovelace_views"] = options.pop("views", data.get("views", []))
            data["views"] = []
        else:
            for settings in (data, options):
                if "views" in settings:
                    settings["views"] = [
                        {key: value for key, value in view.items() if key != "app_id"}
                        for view in settings["views"]
                    ]
    hass.config_entries.async_update_entry(entry, data=data, options=options, version=3)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    runtime: Runtime = hass.data[DOMAIN]
    entry.async_on_unload(entry.add_update_listener(_reload))
    if entry.unique_id == "defaults":
        runtime.apply_settings(entry.options or entry.data)
        return True

    entity_id = entry.data["entity_id"]
    registry = er.async_get(hass)
    registered = registry.async_get(entry.data.get("registry_id", entity_id))
    if registered is not None:
        if registered.platform != "cast":
            raise ServiceValidationError(f"{entity_id} belongs to another integration")
        entity_id = registered.entity_id
    if any(display.entity_id == entity_id for display in runtime.displays.values()):
        raise ServiceValidationError(f"Display {entity_id} is already configured")
    display = Display(
        hass,
        entry.entry_id,
        entry.title,
        entity_id,
        entry.options.get("views", entry.data["views"]),
        runtime.defaults,
        entry.entry_id in runtime.paused,
        entry.options.get("device_ip", entry.data.get("device_ip")) or None,
    )
    if previous := runtime.reloading.get(entry.entry_id):
        display.restore(previous)
    entry.runtime_data = display
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.displays[entry.entry_id] = display
    entry.async_create_background_task(
        hass, display.run(), f"dashboard cast {entity_id}"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    runtime: Runtime = hass.data[DOMAIN]
    if entry.unique_id == "defaults":
        runtime.apply_settings({})
        return True
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    runtime.displays.pop(entry.entry_id, None)
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    if entry.unique_id == "defaults":
        runtime: Runtime = hass.data[DOMAIN]
        runtime.overrides.clear()
        runtime.apply_settings(entry.options or entry.data)
    else:
        runtime = hass.data[DOMAIN]
        if display := runtime.displays.get(entry.entry_id):
            runtime.reloading[entry.entry_id] = display
        try:
            await hass.config_entries.async_reload(entry.entry_id)
        finally:
            runtime.reloading.pop(entry.entry_id, None)
