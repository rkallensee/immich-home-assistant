"""Image device for Immich integration."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CONF_RECENT_DAYS, CONF_WATCHED_ALBUMS, DEFAULT_RECENT_DAYS, DOMAIN
from .hub import ImmichHub

SCAN_INTERVAL = timedelta(minutes=5)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Immich image platform."""

    hub = ImmichHub(
        host=config_entry.data[CONF_HOST], api_key=config_entry.data[CONF_API_KEY]
    )

    recent_days = config_entry.options.get(CONF_RECENT_DAYS, DEFAULT_RECENT_DAYS)

    # Create entities for a random favorite, a random recent and a random image
    async_add_entities(
        [
            ImmichImageFavorite(hass, hub),
            ImmichImageRecent(hass, hub, recent_days=recent_days),
            ImmichImageAll(hass, hub),
        ]
    )

    # Create entities for random image from each watched album
    watched_albums = config_entry.options.get(CONF_WATCHED_ALBUMS, [])
    async_add_entities(
        [
            ImmichImageAlbum(
                hass, hub, album_id=album["id"], album_name=album["albumName"]
            )
            for album in await hub.list_all_albums()
            if album["id"] in watched_albums
        ]
    )

    config_entry.async_on_unload(config_entry.add_update_listener(update_listener))


async def update_listener(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
    """Handle options updates."""
    await hass.config_entries.async_reload(config_entry.entry_id)


class BaseImmichImage(ImageEntity):
    """Base image entity for Immich.

    The Immich server picks a random image; subclasses narrow down where it
    comes from (e.g. favorite images, an album, recent images).
    """

    _attr_has_entity_name = True

    # We want to get a new image every so often, as defined by the refresh interval
    _attr_should_poll = True

    _current_image_bytes: bytes | None = None

    # Only consider images marked as favorite
    _favorites_only = False

    # Only consider images in this album
    _album_id: str | None = None

    def __init__(self, hass: HomeAssistant, hub: ImmichHub) -> None:
        """Initialize the Immich image entity."""
        super().__init__(hass=hass, verify_ssl=True)
        self.hub = hub
        self.hass = hass

        self._attr_extra_state_attributes = {}

        # Set device info to properly associate entities with a device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.host)},
            name="Immich Images",
            manufacturer="Immich",
            model="Image Server",
        )

    async def async_update(self) -> None:
        """Force a refresh of the image."""
        await self._load_and_cache_next_image()

    async def async_image(self) -> bytes | None:
        """Return the current image. If no image is available, load and cache the image."""
        if not self._current_image_bytes:
            await self._load_and_cache_next_image()

        return self._current_image_bytes

    def _taken_after(self) -> datetime | None:
        """Only consider images taken after this point in time (None: no limit)."""
        return None

    async def _get_next_asset_id(self) -> str | None:
        """Ask the Immich server for one random image."""
        assets = await self.hub.search_random_images(
            size=1,
            taken_after=self._taken_after(),
            favorites_only=self._favorites_only,
            album_id=self._album_id,
        )

        if not assets:
            _LOGGER.error("No assets are available")
            return None

        return assets[0]["id"]

    async def _load_and_cache_next_image(self) -> None:
        """Download and cache the image."""
        asset_bytes = None

        while not asset_bytes:
            asset_id = await self._get_next_asset_id()

            if not asset_id:
                return

            asset_bytes = await self.hub.download_asset(asset_id)

            if not asset_bytes:
                await asyncio.sleep(1)
                continue

            asset_info = await self.hub.get_asset_info(asset_id)

            self._attr_extra_state_attributes["media_filename"] = (
                asset_info.get("originalFileName") or ""
            )
            self._attr_extra_state_attributes["media_exif"] = (
                asset_info.get("exifInfo") or ""
            )
            self._attr_extra_state_attributes["media_localdatetime"] = (
                asset_info.get("localDateTime") or ""
            )

            self._current_image_bytes = asset_bytes
            self._attr_image_last_updated = datetime.now()
            self.async_write_ha_state()


class ImmichImageFavorite(BaseImmichImage):
    """Image entity for Immich that displays a random image from the user's favorites."""

    _attr_unique_id = "favorite_image"
    _attr_name = "Immich Images: Random favorite image"
    _favorites_only = True


class ImmichImageAll(BaseImmichImage):
    """Image entity for Immich that displays a random image from the whole library."""

    _attr_unique_id = "any_image"
    _attr_name = "Immich Images: Random image"


class ImmichImageRecent(BaseImmichImage):
    """Image entity for Immich that displays a random image taken in the last days."""

    _attr_unique_id = "recent_image"
    _attr_name = "Immich Images: Random recent image"

    def __init__(self, hass: HomeAssistant, hub: ImmichHub, recent_days: int) -> None:
        """Initialize the Immich image entity."""
        super().__init__(hass, hub)
        self._recent_days = recent_days
        self._attr_extra_state_attributes["recent_days"] = recent_days

    def _taken_after(self) -> datetime | None:
        """Only consider images taken within the configured number of days."""
        return dt_util.utcnow() - timedelta(days=self._recent_days)


class ImmichImageAlbum(BaseImmichImage):
    """Image entity for Immich that displays a random image from a specific album."""

    def __init__(
        self, hass: HomeAssistant, hub: ImmichHub, album_id: str, album_name: str
    ) -> None:
        """Initialize the Immich image entity."""
        super().__init__(hass, hub)
        self._album_id = album_id
        self._attr_unique_id = album_id
        self._attr_name = f"Immich Images: {album_name}"
