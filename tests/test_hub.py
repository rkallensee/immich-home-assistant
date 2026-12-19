"""Tests for the Immich API client."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from homeassistant.core import HomeAssistant

from custom_components.immich_images.hub import ApiError, CannotConnect, ImmichHub

from .conftest import ALBUM_ID, API, HOST, JSON


@pytest.fixture
async def hub(hass: HomeAssistant, aioclient_mock) -> ImmichHub:
    """A hub talking to the mocked Immich server."""
    return ImmichHub(hass, host=HOST, api_key="test-api-key")


@pytest.mark.parametrize(
    ("kwargs", "expected_filter"),
    [
        ({}, {}),
        ({"favorites_only": True}, {"isFavorite": {"eq": True}}),
        ({"album_id": ALBUM_ID}, {"albumIds": {"any": [ALBUM_ID]}}),
        (
            {"taken_after": datetime(2026, 11, 19, 10, 30, tzinfo=timezone.utc)},
            {"takenAt": {"gte": "2026-11-19T10:30:00+00:00"}},
        ),
    ],
)
async def test_random_search_filters(hub, aioclient_mock, kwargs, expected_filter):
    """The random search sends the structured filter as JSON."""
    aioclient_mock.post(f"{API}/search/random", json=[{"id": "a"}], headers=JSON)

    assert await hub.search_random_images(size=3, **kwargs) == [{"id": "a"}]

    _method, url, payload, headers = aioclient_mock.mock_calls[0]
    assert str(url) == f"{API}/search/random"
    assert headers["x-api-key"] == "test-api-key"
    assert payload == {
        "size": 3,
        "filter": {
            "type": {"eq": "IMAGE"},
            "visibility": {"eq": "timeline"},
            **expected_filter,
        },
    }


async def test_random_search_rejects_non_list(hub, aioclient_mock):
    """An answer that is not a list of assets is an API error."""
    aioclient_mock.post(f"{API}/search/random", json={"items": []}, headers=JSON)

    with pytest.raises(ApiError):
        await hub.search_random_images()


async def test_error_status_is_api_error(hub, aioclient_mock):
    """A validation error from Immich is an API error."""
    aioclient_mock.post(
        f"{API}/search/random",
        status=400,
        json={"message": "Validation failed"},
        headers=JSON,
    )

    with pytest.raises(ApiError):
        await hub.search_random_images()


async def test_non_json_answer_is_api_error(hub, aioclient_mock):
    """An HTML page (e.g. from a reverse proxy) is an API error."""
    aioclient_mock.get(f"{API}/albums", text="<html>Starting</html>")

    with pytest.raises(ApiError):
        await hub.list_all_albums()


async def test_timeout_is_cannot_connect(hub, aioclient_mock):
    """A request that times out is a connection error."""
    aioclient_mock.get(f"{API}/albums", exc=asyncio.TimeoutError())

    with pytest.raises(CannotConnect):
        await hub.list_all_albums()


@pytest.mark.parametrize("content_type", ["image/jpeg", "image/png", "image/webp"])
async def test_download_supported_preview(hub, aioclient_mock, content_type):
    """JPEG, PNG and WebP previews are returned with their content type."""
    aioclient_mock.get(
        f"{API}/assets/a/thumbnail?size=preview",
        content=b"picture",
        headers={"Content-Type": content_type},
    )

    assert await hub.download_asset("a") == (b"picture", content_type)


async def test_download_unsupported_preview(hub, aioclient_mock):
    """A preview Home Assistant cannot show is skipped."""
    aioclient_mock.get(
        f"{API}/assets/a/thumbnail",
        content=b"video",
        headers={"Content-Type": "video/mp4"},
    )

    assert await hub.download_asset("a") is None


async def test_download_error_status(hub, aioclient_mock):
    """A preview Immich refuses is skipped."""
    aioclient_mock.get(f"{API}/assets/a/thumbnail", status=404)

    assert await hub.download_asset("a") is None


@pytest.mark.parametrize(
    ("host", "expected_url"),
    [
        ("http://immich.test:2283/", "http://immich.test:2283/api/albums"),
        ("http://immich.test:2283", "http://immich.test:2283/api/albums"),
        ("https://example.test/immich/", "https://example.test/immich/api/albums"),
        ("https://example.test/immich", "https://example.test/immich/api/albums"),
    ],
)
async def test_path_prefix_is_kept(hass: HomeAssistant, aioclient_mock, host, expected_url):
    """A reverse proxy's path prefix stays in front of the API path."""
    aioclient_mock.get(expected_url, json=[], headers=JSON)

    assert await ImmichHub(hass, host=host, api_key="key").list_all_albums() == []
