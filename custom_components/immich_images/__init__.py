"""The immich_images integration."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .hub import ApiError, CannotConnect, ImmichHub, InvalidAuth

PLATFORMS: list[Platform] = [Platform.IMAGE]


@dataclass
class ImmichData:
    """What the platforms need, loaded once at setup."""

    hub: ImmichHub
    albums: list[dict]


type ImmichConfigEntry = ConfigEntry[ImmichData]


async def async_setup_entry(hass: HomeAssistant, entry: ImmichConfigEntry) -> bool:
    """Set up immich_images from a config entry."""

    hub = ImmichHub(hass, host=entry.data[CONF_HOST], api_key=entry.data[CONF_API_KEY])

    # Everything that fails while Immich is not reachable yet happens here and
    # not in the platform: Home Assistant retries a ConfigEntryNotReady raised
    # here, with a growing delay
    try:
        authenticated = await hub.authenticate()
        albums = await hub.list_all_albums() if authenticated else []
    except InvalidAuth as error:
        raise ConfigEntryAuthFailed("Immich does not accept the API key") from error
    except (CannotConnect, ApiError) as error:
        raise ConfigEntryNotReady(f"Cannot reach Immich: {error!r}") from error

    if not authenticated:
        # Home Assistant asks the user for a new API key (the reauth flow)
        raise ConfigEntryAuthFailed("Immich does not accept the API key")

    entry.runtime_data = ImmichData(hub=hub, albums=albums)
    entry.async_on_unload(entry.add_update_listener(update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def update_listener(hass: HomeAssistant, entry: ImmichConfigEntry) -> None:
    """Handle options updates."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ImmichConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
