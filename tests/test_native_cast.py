"""Exercise the schedule and Cast action against Home Assistant Core."""

from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant import config_entries, loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.components.cast import services as cast_services
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.native_dashboard_cast import (
    CONFIG_SCHEMA,
    async_setup,
)
from custom_components.native_dashboard_cast.config_flow import NativeCastConfigFlow
from custom_components.native_dashboard_cast.model import DOMAIN, NATIVE_APP, Defaults
from custom_components.native_dashboard_cast.monitor import Display

PLAYER = "media_player.kitchen"
GROUP = "media_player.house"
CAST_DATA = {"entity_id": PLAYER, "dashboard_path": "lovelace", "view_path": "nginx"}


@pytest.fixture
async def hass(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    assert await async_load_base_functionality(hass)
    er.async_get(hass).async_get_or_create(
        "media_player", "cast", "kitchen", suggested_object_id="kitchen"
    )
    hass.states.async_set(PLAYER, "off", {"app_id": "E8C28D3C"})
    await async_setup(hass, {})
    yield hass
    await hass.async_stop(force=True)


@pytest.fixture
def receiver(hass, monkeypatch):
    cast = AsyncMock()
    stop = AsyncMock()
    volume = AsyncMock()
    # Keep Core's registration and schema, replacing only the hardware handler.
    monkeypatch.setattr(cast_services, "_handle_show_view", cast)
    cast_services.async_setup_services(hass)
    hass.services.async_register("media_player", "turn_off", stop)
    hass.services.async_register("media_player", "volume_set", volume)
    return SimpleNamespace(cast=cast, stop=stop, volume=volume)


@pytest.fixture
def display(hass):
    result = Display(
        hass,
        "entry",
        "Kitchen",
        PLAYER,
        [
            {
                "dashboard_path": "lovelace",
                "view_path": "nginx",
                "volume": 5,
                "speaker_groups": [GROUP],
            }
        ],
        Defaults(),
        False,
    )
    hass.data[DOMAIN].displays["entry"] = result
    return result


async def test_native_service_and_recovery(hass, receiver, display):
    await display._check()
    assert receiver.cast.await_args.args[0].data == CAST_DATA
    assert display.status == "starting"

    await display._check()
    assert receiver.cast.await_count == 1

    hass.states.async_set(PLAYER, "playing", {"app_id": NATIVE_APP})
    await display._check()
    assert display.status == "casting"
    assert receiver.volume.await_args.args[0].data["volume_level"] == 0.05

    hass.states.async_set(PLAYER, "idle", {"app_id": "233637DE"})
    await display._check()
    assert display.status == "media_active"
    assert receiver.cast.await_count == 1
    assert receiver.stop.await_count == 0

    hass.states.async_set(PLAYER, "unavailable")
    await display._check()
    assert display.status == "offline"
    hass.states.async_set(PLAYER, "off")
    await display._check()
    assert receiver.cast.await_count == 2


async def test_group_and_pause_preserve_unmanaged_apps(hass, receiver, display):
    hass.states.async_set(GROUP, "paused")
    await display._check()
    assert display.status == "group_active"
    receiver.cast.assert_not_awaited()

    hass.states.async_set(GROUP, "off")
    hass.states.async_set(PLAYER, "playing", {"app_id": NATIVE_APP})
    await display._check()
    assert display.status == "external_cast"

    await hass.services.async_call(
        DOMAIN, "stop_casting", {"entity_id": PLAYER}, blocking=True
    )
    await display._check()
    receiver.stop.assert_not_awaited()

    await hass.services.async_call(DOMAIN, "resume_casting", {}, blocking=True)
    hass.states.async_set(PLAYER, "off")
    await display._check()
    hass.states.async_set(PLAYER, "playing", {"app_id": NATIVE_APP})
    await display._check()

    await hass.services.async_call(DOMAIN, "stop_casting", {}, blocking=True)
    await display._check()
    await display._check()
    receiver.stop.assert_awaited_once()


async def test_timeout_backoff(hass, receiver, display, monkeypatch):
    clock = 100.0
    monkeypatch.setattr(
        "custom_components.native_dashboard_cast.monitor.monotonic", lambda: clock
    )
    await display._check()
    clock = 135.0
    await display._check()
    assert display.status == "retrying"
    await display._check()
    assert receiver.cast.await_count == 1
    clock = 140.0
    await display._check()
    assert receiver.cast.await_count == 2


async def test_runtime_timing_action(hass):
    await hass.services.async_call(
        DOMAIN, "set_start_time", {"time": "07:10"}, blocking=True
    )
    assert hass.data[DOMAIN].defaults.start == "07:10:00"


async def test_flow_and_yaml_validation(hass):
    flow = NativeCastConfigFlow()
    flow.hass = hass
    result = await flow.async_step_user()
    assert result["menu_options"] == ["display", "defaults"]
    result = await flow.async_step_view()
    assert result["data_schema"]({"view_path": "nginx"})["dashboard_path"] == "lovelace"
    result = await flow.async_step_view(
        {"dashboard_path": "https://example.net", "view_path": "nginx"}
    )
    assert result["errors"] == {"base": "invalid_view"}

    validated = CONFIG_SCHEMA(
        {
            DOMAIN: {
                "displays": [{"entity_id": PLAYER, "views": [{"view_path": "nginx"}]}]
            }
        }
    )
    assert validated[DOMAIN]["displays"][0]["views"][0]["dashboard_path"] == "lovelace"


@pytest.mark.parametrize(
    ("now", "expected"), [(time(23), True), (time(1), True), (time(7), False)]
)
def test_midnight_and_global_gate(now, expected):
    from custom_components.native_dashboard_cast.model import active_view

    views = [{"view_path": "night", "start": "22:00", "end": "07:00"}]
    defaults = Defaults(gate="input_boolean.enabled")
    assert bool(active_view(views, now, defaults, lambda _: "on")) is expected
    assert active_view(views, now, defaults, lambda _: "unavailable") is None
