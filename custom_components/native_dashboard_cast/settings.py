"""Shared configuration validation for the UI, YAML and actions."""

from urllib.parse import urlsplit

import voluptuous as vol
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import selector

from .model import LEVELS


def page_url(value: str) -> str:
    """Store the HTTPS address registered for the Cast app."""
    try:
        parsed = urlsplit(value)
        parsed.port
    except ValueError as err:
        raise vol.Invalid("Invalid HTTPS address") from err
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise vol.Invalid("Use a full HTTPS URL without embedded credentials")
    return value


def app_id(value: str) -> str:
    """Normalize Google's receiver app ID and reject the Home Assistant receiver."""
    validated = vol.Match(r"^[A-F0-9]{8}$")(value.strip().upper())
    if validated in {"A078F6B0", "E8C28D3C", "CC1AD845", "84912283"}:
        raise vol.Invalid("Enter the ID of your own Google Cast Web Receiver")
    return validated


def time_string(value) -> str:
    """Normalize Home Assistant time inputs to a stored string."""
    return cv.time(value).isoformat()


INTERVAL = vol.All(vol.Coerce(int), vol.Range(min=5, max=300))
VOLUME = vol.All(vol.Coerce(float), vol.Range(min=0, max=100))
MEDIA_PLAYER = vol.All(cv.entity_id, vol.Match(r"^media_player\."))
GLOBAL_FIELDS = {
    vol.Optional("interval", default=45): INTERVAL,
    vol.Optional("start", default="00:00:00"): time_string,
    vol.Optional("end", default="00:00:00"): time_string,
    vol.Optional("gate"): cv.entity_id,
    vol.Optional("gate_state"): cv.string,
    vol.Optional("notifications", default=True): cv.boolean,
    vol.Optional("logging_level", default="warning"): vol.In(LEVELS),
}
VIEW_FIELDS = {
    vol.Required("page_url"): vol.All(cv.string, page_url),
    vol.Required("app_id"): vol.All(cv.string, app_id),
    vol.Optional("start"): time_string,
    vol.Optional("end"): time_string,
    vol.Optional("gate"): cv.entity_id,
    vol.Optional("gate_state"): cv.string,
    vol.Optional("volume"): VOLUME,
    vol.Optional("speaker_groups", default=list): [MEDIA_PLAYER],
}
VIEW_SCHEMA = vol.Schema(VIEW_FIELDS)
DISPLAY_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): MEDIA_PLAYER,
        vol.Optional("name"): cv.string,
        vol.Required("views"): vol.All([VIEW_SCHEMA], vol.Length(min=1)),
    }
)
CAST_PLAYER = selector.EntitySelector(
    selector.EntitySelectorConfig(
        filter={"integration": "cast", "domain": "media_player"}
    )
)
CAST_GROUPS = selector.EntitySelector(
    selector.EntitySelectorConfig(
        filter={"integration": "cast", "domain": "media_player"}, multiple=True
    )
)
ENTITY = selector.EntitySelector()
TIME = selector.TimeSelector()
NUMBER = selector.NumberSelector(
    selector.NumberSelectorConfig(min=0, max=100, mode=selector.NumberSelectorMode.BOX)
)
