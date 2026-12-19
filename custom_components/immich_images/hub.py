"""Hub for Immich integration."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_HEADER_API_KEY = "x-api-key"
_LOGGER = logging.getLogger(__name__)

# Immich serves previews as JPEG, or as WebP when its image settings say so
_ALLOWED_MIME_TYPES = ["image/png", "image/jpeg", "image/webp"]

# How long one request to Immich may take in total
_TIMEOUT = aiohttp.ClientTimeout(total=30)

# How much of an error response body is logged
_LOGGED_BODY_LENGTH = 500


class ImmichHub:
    """Immich API hub."""

    def __init__(self, hass: HomeAssistant, host: str, api_key: str) -> None:
        """Initialize."""
        # Home Assistant's shared session: it reuses connections and is closed by Home Assistant
        self._session = async_get_clientsession(hass)
        # Kept as configured: the device is identified by it
        self.host = host
        # No trailing slash, so that the path prefix of a reverse proxy
        # (e.g. https://example.com/immich) is kept in front of /api/...
        self._base_url = host.rstrip("/")
        self.api_key = api_key

    async def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        accept: str = "application/json",
    ) -> tuple[int, bytes, str]:
        """Send one request and return its status, body and content type.

        A connection problem or a timeout raises CannotConnect.
        """
        url = f"{self._base_url}{path}"
        headers = {"Accept": accept, _HEADER_API_KEY: self.api_key}

        try:
            async with self._session.request(
                method, url, headers=headers, json=payload, timeout=_TIMEOUT
            ) as response:
                return response.status, await response.read(), response.content_type
        except (aiohttp.ClientError, asyncio.TimeoutError) as exception:
            _LOGGER.error("Error connecting to the API: %r", exception)
            raise CannotConnect from exception

    async def _request_json(
        self, method: str, path: str, payload: dict | None = None
    ) -> Any:
        """Send a request that must succeed and return its decoded JSON body.

        A rejected API key raises InvalidAuth, any other answer ApiError.
        """
        status, body, _content_type = await self._request(method, path, payload)

        if status in (401, 403):
            _LOGGER.error("Error from API: API key rejected: %s", body[:_LOGGED_BODY_LENGTH])
            raise InvalidAuth()

        if status != 200:
            _LOGGER.error(
                "Error from API: status=%d body=%s", status, body[:_LOGGED_BODY_LENGTH]
            )
            raise ApiError()

        try:
            return json.loads(body)
        except ValueError as exception:
            # e.g. the error page of a reverse proxy
            _LOGGER.error("Error from API: not JSON: %s", body[:_LOGGED_BODY_LENGTH])
            raise ApiError() from exception

    async def authenticate(self) -> bool:
        """Test if we can authenticate with the host.

        False only when Immich does not accept the API key. Any other error
        (e.g. Immich or its reverse proxy still starting) raises CannotConnect.
        """
        status, body, _content_type = await self._request(
            "POST", "/api/auth/validateToken"
        )

        if status in (401, 403):
            _LOGGER.error("Error from API: body=%s", body[:_LOGGED_BODY_LENGTH])
            return False

        if status != 200:
            _LOGGER.error(
                "Error from API: status=%d body=%s", status, body[:_LOGGED_BODY_LENGTH]
            )
            raise CannotConnect(f"Immich answered with status {status}")

        try:
            auth_result = json.loads(body)
        except ValueError as exception:
            _LOGGER.error("Error from API: not JSON: %s", body[:_LOGGED_BODY_LENGTH])
            raise CannotConnect("Immich did not answer with JSON") from exception

        if not isinstance(auth_result, dict) or not auth_result.get("authStatus"):
            _LOGGER.error("Error from API: body=%s", body[:_LOGGED_BODY_LENGTH])
            return False

        return True

    async def get_my_user_info(self) -> dict:
        """Get user info."""
        return await self._request_json("GET", "/api/users/me")

    async def get_asset_info(self, asset_id: str) -> dict | None:
        """Get asset info."""
        return await self._request_json("GET", f"/api/assets/{asset_id}")

    async def download_asset(self, asset_id: str) -> tuple[bytes, str] | None:
        """Download the asset's preview: its bytes and content type.

        None when Immich refuses it or it is not a picture Home Assistant can show.
        """
        status, body, content_type = await self._request(
            "GET", f"/api/assets/{asset_id}/thumbnail?size=preview", accept="*/*"
        )

        if status in (401, 403):
            _LOGGER.error("Error from API: API key rejected")
            raise InvalidAuth()

        if status != 200:
            _LOGGER.error("Error from API: status=%d", status)
            return None

        if content_type not in _ALLOWED_MIME_TYPES:
            _LOGGER.error("MIME type is not supported: %s", content_type)
            return None

        return body, content_type

    async def search_random_images(
        self,
        size: int = 1,
        taken_after: datetime | None = None,
        favorites_only: bool = False,
        album_id: str | None = None,
    ) -> list[dict]:
        """Get random images from the timeline, picked by the Immich server.

        Optionally limited to favorites, to one album, or to images taken
        after the given point in time. Uses the structured `filter` object,
        which needs Immich 3.2 or later.
        """
        search_filter: dict = {
            "type": {"eq": "IMAGE"},
            "visibility": {"eq": "timeline"},
        }
        if favorites_only:
            search_filter["isFavorite"] = {"eq": True}
        if album_id is not None:
            search_filter["albumIds"] = {"any": [album_id]}
        if taken_after is not None:
            search_filter["takenAt"] = {
                "gte": taken_after.astimezone(timezone.utc).isoformat(
                    timespec="seconds"
                )
            }

        assets = await self._request_json(
            "POST", "/api/search/random", {"size": size, "filter": search_filter}
        )

        if not isinstance(assets, list):
            _LOGGER.error("Error from API: random search did not answer with a list")
            raise ApiError()

        return [asset for asset in assets if isinstance(asset, dict)]

    async def list_all_albums(self) -> list[dict]:
        """List all albums."""
        return await self._request_json("GET", "/api/albums")


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""


class ApiError(HomeAssistantError):
    """Error to indicate that the API returned an error."""
