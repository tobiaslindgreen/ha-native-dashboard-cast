"""Settings and receiver state rules."""

import re
from dataclasses import dataclass
from datetime import time

DOMAIN = "native_dashboard_cast"
NATIVE_APP = "A078F6B0"
IDLE_APPS = {None, "", "E8C28D3C"}
IDLE_STATES = {"off", "idle", "standby", "on"}
BUSY_STATES = {"playing", "paused", "buffering"}
UNAVAILABLE_STATES = {"unavailable", "unknown"}
ENABLED_STATES = {"on", "true", "home", "open"}
LEVELS = ["debug", "info", "warning", "error", "critical"]


@dataclass
class Defaults:
    """Defaults shared by displays."""

    interval: int = 45
    start: str = "00:00:00"
    end: str = "00:00:00"
    gate: str = ""
    gate_state: str = ""
    notifications: bool = True


def in_window(now: time, start: str, end: str) -> bool:
    """Use a half-open local time window, with equal endpoints meaning all day."""
    beginning = time.fromisoformat(start)
    ending = time.fromisoformat(end)
    if beginning == ending:
        return True
    if beginning < ending:
        return beginning <= now < ending
    return now >= beginning or now < ending


def gate_allows(state: str | None, expected: str) -> bool:
    """Treat unavailable or missing gates as closed."""
    if state is None or state in UNAVAILABLE_STATES:
        return False
    return state == expected if expected else state.lower() in ENABLED_STATES


def active_view(
    views: list[dict], now: time, defaults: Defaults, gate_state
) -> tuple[int, dict] | None:
    """Return the first scheduled view with an open gate."""
    if defaults.gate and not gate_allows(
        gate_state(defaults.gate), defaults.gate_state
    ):
        return None
    for index, view in enumerate(views):
        start = view.get("start") or defaults.start
        end = view.get("end") or defaults.end
        if not in_window(now, start, end):
            continue
        gate = view.get("gate")
        if not gate or gate_allows(gate_state(gate), view.get("gate_state", "")):
            return index, view
    return None


def receiver_mode(state: str | None, app_id: str | None) -> str:
    """Distinguish the native receiver, other apps, and a free display."""
    if state is None or state in UNAVAILABLE_STATES:
        return "offline"
    if app_id == NATIVE_APP:
        return "native"
    if app_id in IDLE_APPS and state in IDLE_STATES:
        return "idle"
    return "busy"


def valid_path(path: str) -> bool:
    """Accept dashboard and view slugs used by the native Cast action."""
    return re.fullmatch(r"[a-zA-Z0-9_-]+", path) is not None
