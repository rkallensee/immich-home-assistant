"""Shared fixtures for the Immich Images tests."""
from __future__ import annotations

from collections.abc import Callable

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from homeassistant.const import CONF_API_KEY, CONF_HOST

from custom_components.immich_images.const import CONF_WATCHED_ALBUMS, DOMAIN

HOST = "http://immich.test:2283/"
API = "http://immich.test:2283/api"
ALBUM_ID = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
JSON = {"Content-Type": "application/json"}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load the integration from custom_components in every test."""
    return


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """A config entry that watches one album."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Test @ immich.test",
        data={CONF_HOST: HOST, CONF_API_KEY: "test-api-key"},
        options={CONF_WATCHED_ALBUMS: [ALBUM_ID]},
    )


@pytest.fixture
def mock_immich(aioclient_mock: AiohttpClientMocker) -> Callable[..., None]:
    """Register answers of a working Immich server."""

    def register(
        *, random_ids: list[str] | None = None, preview_type: str = "image/jpeg"
    ) -> None:
        ids = ["asset-1", "asset-2", "asset-3"] if random_ids is None else random_ids
        aioclient_mock.post(
            f"{API}/auth/validateToken", json={"authStatus": True}, headers=JSON
        )
        aioclient_mock.get(
            f"{API}/albums",
            json=[{"id": ALBUM_ID, "albumName": "Holidays"}],
            headers=JSON,
        )
        aioclient_mock.post(
            f"{API}/search/random",
            json=[{"id": asset_id, "type": "IMAGE"} for asset_id in ids],
            headers=JSON,
        )
        for asset_id in ids:
            aioclient_mock.get(
                f"{API}/assets/{asset_id}/thumbnail",
                content=f"bytes of {asset_id}".encode(),
                headers={"Content-Type": preview_type},
            )
            aioclient_mock.get(
                f"{API}/assets/{asset_id}",
                json={
                    "id": asset_id,
                    "originalFileName": f"{asset_id}.jpg",
                    "localDateTime": "2026-12-01T10:00:00.000Z",
                    "exifInfo": {"make": "Test"},
                },
                headers=JSON,
            )

    return register
