"""Expose each display's scheduling and receiver status."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import EntityCategory

from .monitor import Display


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([CastStatusSensor(entry.entry_id, entry.runtime_data)])


class CastStatusSensor(SensorEntity):
    """Show receiver detection separately from actual page rendering."""

    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:cast"

    def __init__(self, entry_id: str, display: Display) -> None:
        self._display = display
        self._attr_name = f"{display.title} Cast status"
        self._attr_unique_id = f"{entry_id}_status"

    @property
    def native_value(self) -> str:
        return self._display.status

    @property
    def extra_state_attributes(self) -> dict:
        return self._display.attributes

    async def async_added_to_hass(self) -> None:
        self._display.watch(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        self._display.watch(None)
