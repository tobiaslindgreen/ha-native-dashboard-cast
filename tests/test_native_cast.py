"""Exercise the schedule and Cast action against Home Assistant Core."""

import asyncio
from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from catt import cli as catt_cli
from click.testing import CliRunner
from homeassistant import config_entries, loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.native_dashboard_cast import (
    CONFIG_SCHEMA,
    async_migrate_entry,
    async_setup,
)
from custom_components.native_dashboard_cast.catt_runner import CattError, cast_site
from custom_components.native_dashboard_cast.config_flow import NativeCastConfigFlow
from custom_components.native_dashboard_cast.model import (
    DASHCAST_APP_ID,
    DOMAIN,
    Defaults,
)
from custom_components.native_dashboard_cast.monitor import Display

PLAYER = "media_player.kitchen"
GROUP = "media_player.house"
HUB = "192.168.86.50"
PAGE = "http://192.168.86.99"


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
    monkeypatch.setattr(
        "custom_components.native_dashboard_cast.monitor.cast_site", cast
    )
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
                "page_url": PAGE,
                "volume": 5,
                "speaker_groups": [GROUP],
            }
        ],
        Defaults(),
        False,
        HUB,
    )
    hass.data[DOMAIN].displays["entry"] = result
    return result


async def test_native_service_and_recovery(hass, receiver, display):
    await display._check()
    receiver.cast.assert_awaited_once_with(HUB, PAGE)
    assert display.status == "starting"

    await display._check()
    assert receiver.cast.await_count == 1

    hass.states.async_set(PLAYER, "playing", {"app_id": DASHCAST_APP_ID})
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
    hass.states.async_set(PLAYER, "playing", {"app_id": DASHCAST_APP_ID})

    await hass.services.async_call(
        DOMAIN, "stop_casting", {"entity_id": PLAYER}, blocking=True
    )
    await display._check()
    receiver.stop.assert_not_awaited()

    await hass.services.async_call(DOMAIN, "resume_casting", {}, blocking=True)
    hass.states.async_set(PLAYER, "off")
    await display._check()
    hass.states.async_set(PLAYER, "playing", {"app_id": DASHCAST_APP_ID})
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
    assert result["data_schema"]({"page_url": PAGE})["page_url"] == PAGE
    result = await flow.async_step_view({"page_url": "file:///etc/hosts"})
    assert result["errors"] == {"base": "invalid_view"}

    validated = CONFIG_SCHEMA(
        {DOMAIN: {"displays": [{"entity_id": PLAYER, "views": [{"page_url": PAGE}]}]}}
    )
    assert validated[DOMAIN]["displays"][0]["views"][0]["page_url"] == PAGE


async def test_switches_pages_without_repeated_casts(hass, receiver, display):
    await display._check()
    hass.states.async_set(PLAYER, "idle", {"app_id": DASHCAST_APP_ID})
    await display._check()
    assert display.status == "casting"

    next_page = PAGE + "/night"
    display.views.insert(0, {"page_url": next_page})
    await display._check()
    await display._check()
    await display._check()
    assert display.status == "casting"
    assert receiver.cast.await_count == 2
    receiver.cast.assert_awaited_with(HUB, next_page)


async def test_catt_process_gets_arguments_and_keeps_url_out_of_command_line(
    monkeypatch,
):
    process = SimpleNamespace(
        communicate=AsyncMock(return_value=(None, b"")), returncode=0
    )
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    await cast_site(HUB, PAGE)
    assert spawn.await_args.args[1:] == (
        "-m",
        "catt.cli",
        "--device=" + HUB,
        "cast_site",
        "-",
    )
    process.communicate.assert_awaited_once_with((PAGE + "\n").encode())


@pytest.mark.parametrize(
    ("error", "expected"),
    [(TimeoutError, CattError), (asyncio.CancelledError, asyncio.CancelledError)],
)
async def test_catt_kills_and_reaps_process_on_timeout_or_cancel(
    monkeypatch, error, expected
):
    killed = []
    process = SimpleNamespace(
        communicate=AsyncMock(side_effect=error),
        returncode=None,
        kill=lambda: killed.append(True),
        wait=AsyncMock(),
    )
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", AsyncMock(return_value=process)
    )
    with pytest.raises(expected):
        await cast_site(HUB, PAGE)
    assert killed
    process.wait.assert_awaited_once()


async def test_catt_failure_applies_a_delay_and_keeps_diagnostics_private(
    hass, receiver, display, monkeypatch
):
    clock = 100.0
    monkeypatch.setattr(
        "custom_components.native_dashboard_cast.monitor.monotonic", lambda: clock
    )
    receiver.cast.side_effect = CattError("failed")
    await display._check()
    await display._check()
    assert display.status == "retrying"
    assert receiver.cast.await_count == 1
    assert PAGE not in str(display.attributes)
    clock = 105.0
    receiver.cast.side_effect = None
    await display._check()
    assert receiver.cast.await_count == 2


def test_installed_catt_cast_site_reads_local_url_from_stdin(monkeypatch):
    cast = SimpleNamespace(cc_name="Kitchen", load_url=lambda url: received.append(url))
    received = []
    monkeypatch.setattr(catt_cli, "setup_cast", lambda *args, **kwargs: cast)
    result = CliRunner().invoke(
        catt_cli.cli,
        ["--device=" + HUB, "cast_site", "-"],
        input=PAGE + "\n",
        obj={"options": {}, "aliases": {}},
    )
    assert result.exit_code == 0, result.output
    assert received == [PAGE]


async def test_migration_retains_v2_page_urls_and_schedules():
    entry = SimpleNamespace(
        version=2,
        unique_id="display",
        data={"views": [{"page_url": PAGE, "app_id": "12345678"}]},
        options={"views": [{"page_url": PAGE, "app_id": "12345678", "start": "08:00"}]},
    )

    def update(entry, **fields):
        for key, value in fields.items():
            setattr(entry, key, value)

    hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=update))
    assert await async_migrate_entry(hass, entry)
    assert entry.version == 3
    assert entry.data["views"] == [{"page_url": PAGE}]
    assert entry.options["views"] == [{"page_url": PAGE, "start": "08:00"}]


@pytest.mark.parametrize(
    ("now", "expected"), [(time(23), True), (time(1), True), (time(7), False)]
)
def test_midnight_and_global_gate(now, expected):
    from custom_components.native_dashboard_cast.model import active_view

    views = [{"view_path": "night", "start": "22:00", "end": "07:00"}]
    defaults = Defaults(gate="input_boolean.enabled")
    assert bool(active_view(views, now, defaults, lambda _: "on")) is expected
    assert active_view(views, now, defaults, lambda _: "unavailable") is None
