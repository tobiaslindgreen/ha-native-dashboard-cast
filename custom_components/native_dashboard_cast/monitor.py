"""Keep a selected Lovelace view on one Google Cast display."""

import asyncio
import logging
from time import monotonic

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from .model import BUSY_STATES, Defaults, active_view, receiver_mode

_LOGGER = logging.getLogger(__package__)
CONFIRM_TIMEOUT = 35
OFFLINE_NOTICE_DELAY = 120
MAX_RETRY_DELAY = 300


class Display:
    """Serialize casting, retries, and pause commands for one display."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        title: str,
        entity_id: str,
        views: list[dict],
        defaults: Defaults,
        paused: bool,
    ) -> None:
        self.hass = hass
        self.title = title
        self.entity_id = entity_id
        self.views = views
        self.defaults = defaults
        self.paused = paused
        self.status = "starting"
        self.attempts = 0
        self.last_request: str | None = None
        self._selected: int | None = None
        self._sent_view: int | None = None
        self._pending_until: float | None = None
        self._stop_until = 0.0
        self._owns_receiver = False
        self._volume_set = False
        self._retry_at = 0.0
        self._failures = 0
        self._offline_since: float | None = None
        self._notice_open = False
        self._notice_id = f"native_dashboard_cast_{entry_id}"
        self._wakeup = asyncio.Event()
        self._lock = asyncio.Lock()
        self._listener = None

    @property
    def attributes(self) -> dict:
        return {
            "media_player": self.entity_id,
            "scheduled_view": (
                self.views[self._selected]["view_path"]
                if self._selected is not None
                else None
            ),
            "cast_requests": self.attempts,
            "last_request": self.last_request,
        }

    def restore(self, previous: "Display") -> None:
        """Keep ownership across an options reload on the same display."""
        if self.entity_id == previous.entity_id:
            self._owns_receiver = previous._owns_receiver
            self._pending_until = previous._pending_until
            self.attempts = previous.attempts
            self.last_request = previous.last_request

    def _mode(self) -> str:
        registered = er.async_get(self.hass).async_get(self.entity_id)
        if registered is None or registered.platform != "cast":
            return "offline"
        state = self.hass.states.get(self.entity_id)
        return receiver_mode(
            state.state if state else None,
            state.attributes.get("app_id") if state else None,
        )

    def _state(self, entity_id: str) -> str | None:
        state = self.hass.states.get(entity_id)
        return state.state if state else None

    @callback
    def _changed(self, _event) -> None:
        self.wake()

    @callback
    def wake(self) -> None:
        self._wakeup.set()

    @callback
    def watch(self, listener):
        self._listener = listener

    def _publish(self, status: str) -> None:
        self.status = status
        if self._listener:
            self._listener()

    def _clear_notice(self) -> None:
        if self._notice_open:
            persistent_notification.async_dismiss(self.hass, self._notice_id)
            self._notice_open = False

    def _reset_cast(self) -> None:
        self._pending_until = None
        self._owns_receiver = False
        self._sent_view = None
        self._volume_set = False

    def _retry(self, now: float, reason: str) -> None:
        self._failures += 1
        delay = min(5 * 2 ** min(self._failures - 1, 6), MAX_RETRY_DELAY)
        self._retry_at = now + delay
        self._pending_until = None
        _LOGGER.warning("%s: %s. Retry in %s seconds", self.entity_id, reason, delay)
        self._publish("retrying")

    async def set_paused(self, paused: bool) -> None:
        async with self._lock:
            self.paused = paused
            if not paused:
                self._retry_at = 0
                self._failures = 0
            self.wake()

    async def run(self) -> None:
        """Wake on Cast or gate state changes and check schedules on a timer."""
        watched = {self.entity_id}
        for view in self.views:
            watched.update(view.get("speaker_groups", []))
            if gate := view.get("gate"):
                watched.add(gate)
        unsubscribe = async_track_state_change_event(self.hass, watched, self._changed)
        unsubscribe_global = None
        global_gate = None
        try:
            while True:
                self._wakeup.clear()
                if self.defaults.gate != global_gate:
                    if unsubscribe_global:
                        unsubscribe_global()
                        unsubscribe_global = None
                    global_gate = self.defaults.gate
                    if global_gate and global_gate not in watched:
                        unsubscribe_global = async_track_state_change_event(
                            self.hass, [global_gate], self._changed
                        )
                async with self._lock:
                    await self._check()
                delay = float(self.defaults.interval)
                now = monotonic()
                # Check the wall clock on minute boundaries as well as polling.
                wall = dt_util.now()
                delay = min(delay, 60 - wall.second - wall.microsecond / 1e6)
                for deadline in (
                    self._pending_until,
                    self._retry_at,
                    self._stop_until,
                    (
                        self._offline_since + OFFLINE_NOTICE_DELAY
                        if self._offline_since is not None
                        else None
                    ),
                ):
                    if deadline and deadline > now:
                        delay = min(delay, deadline - now)
                try:
                    async with asyncio.timeout(delay):
                        await self._wakeup.wait()
                except TimeoutError:
                    pass
        finally:
            unsubscribe()
            if unsubscribe_global:
                unsubscribe_global()
            self._clear_notice()

    async def _check(self) -> None:
        now = monotonic()
        mode = self._mode()
        selected = (
            None
            if self.paused
            else active_view(
                self.views, dt_util.now().time(), self.defaults, self._state
            )
        )
        self._selected = selected[0] if selected else None
        if mode == "offline":
            self._reset_cast()
            if self._offline_since is None:
                self._offline_since = now
            if (
                selected
                and self.defaults.notifications
                and not self._notice_open
                and now - self._offline_since >= OFFLINE_NOTICE_DELAY
            ):
                persistent_notification.async_create(
                    self.hass,
                    f"Google Cast entity {self.entity_id} is unavailable.",
                    self.title,
                    self._notice_id,
                )
                self._notice_open = True
            if not selected or not self.defaults.notifications:
                self._clear_notice()
            self._publish(
                "offline" if selected else "paused" if self.paused else "scheduled_off"
            )
            return

        self._offline_since = None
        self._clear_notice()
        if mode == "native" and self._pending_until is not None:
            self._pending_until = None
            self._owns_receiver = True
            self._retry_at = 0
            self._failures = 0
        elif mode == "busy" or (mode == "idle" and self._owns_receiver):
            self._reset_cast()
            self._retry_at = 0
            self._failures = 0
        if mode == "busy":
            self._publish("paused" if self.paused else "media_active")
            return

        protected_views = [selected[1]] if selected else []
        if self._sent_view is not None:
            protected_views.append(self.views[self._sent_view])
        if any(
            self._state(group) in BUSY_STATES
            for view in protected_views
            for group in view.get("speaker_groups", [])
        ):
            self._publish("group_active")
            return

        if not selected:
            if self._owns_receiver and mode == "native" and now >= self._stop_until:
                self._stop_until = now + CONFIRM_TIMEOUT
                try:
                    await self.hass.services.async_call(
                        "media_player",
                        "turn_off",
                        {"entity_id": self.entity_id},
                        blocking=True,
                    )
                except HomeAssistantError as err:
                    _LOGGER.warning(
                        "%s: could not stop dashboard: %s", self.entity_id, err
                    )
            if self._pending_until is not None and now >= self._pending_until:
                self._reset_cast()
            self._publish("paused" if self.paused else "scheduled_off")
            return

        index, view = selected
        if mode == "native" and not self._owns_receiver:
            self._publish("external_cast")
            return
        if self._pending_until is not None:
            if now < self._pending_until:
                self._publish("starting")
            else:
                self._retry(now, "The native Cast receiver did not appear")
            return
        if now < self._stop_until:
            if mode != "idle":
                self._publish("stopping")
                return
            self._stop_until = 0
        if self._owns_receiver and self._sent_view == index:
            await self._apply_volume(view)
            self._publish("casting")
            return
        if now < self._retry_at:
            self._publish("retrying")
            return
        if not self.hass.services.has_service("cast", "show_lovelace_view"):
            self._retry(now, "The Google Cast action is unavailable")
            return

        self.attempts += 1
        self.last_request = dt_util.now().isoformat()
        try:
            await self.hass.services.async_call(
                "cast",
                "show_lovelace_view",
                {
                    "entity_id": self.entity_id,
                    "dashboard_path": view["dashboard_path"],
                    "view_path": view["view_path"],
                },
                blocking=True,
            )
        except HomeAssistantError as err:
            self._retry(now, str(err))
            return
        self._sent_view = index
        self._volume_set = False
        self._pending_until = now + CONFIRM_TIMEOUT
        self._publish("starting")
        if mode == "native":
            self.wake()

    async def _apply_volume(self, view: dict) -> None:
        volume = view.get("volume")
        if self._volume_set or volume is None:
            return
        self._volume_set = True
        try:
            await self.hass.services.async_call(
                "media_player",
                "volume_set",
                {"entity_id": self.entity_id, "volume_level": volume / 100},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("%s: could not set volume: %s", self.entity_id, err)
