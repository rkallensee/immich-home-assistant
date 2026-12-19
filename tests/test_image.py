"""Tests for the image entities."""
from __future__ import annotations

from datetime import timedelta

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.components.image import async_get_image
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.immich_images.const import CONF_REFRESH_INTERVAL, CONF_WATCHED_ALBUMS

from .conftest import ALBUM_ID, API, JSON
from .test_init import ENTITY_IDS

FAVORITE, RECENT, RANDOM, ALBUM = ENTITY_IDS


async def _setup(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


def _search_payloads(aioclient_mock) -> list[dict]:
    return [
        payload
        for method, url, payload, _headers in aioclient_mock.mock_calls
        if url.path == "/api/search/random"
    ]


async def test_image_and_attributes(hass: HomeAssistant, config_entry, mock_immich):
    """An entity shows a random image, with its metadata as attributes."""
    mock_immich(preview_type="image/webp")
    await _setup(hass, config_entry)

    image = await async_get_image(hass, RANDOM)

    assert image.content == b"bytes of asset-1"
    assert image.content_type == "image/webp"
    attributes = hass.states.get(RANDOM).attributes
    assert attributes["media_filename"] == "asset-1.jpg"
    assert attributes["media_localdatetime"] == "2026-12-01T10:00:00.000Z"
    assert attributes["media_exif"] == {"make": "Test"}


@pytest.mark.parametrize(
    ("entity_id", "expected_keys"),
    [
        (FAVORITE, {"isFavorite"}),
        (RECENT, {"takenAt"}),
        (RANDOM, set()),
        (ALBUM, {"albumIds"}),
    ],
)
async def test_entity_filters(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock, entity_id, expected_keys
):
    """Each entity asks Immich for random images with its own filter."""
    mock_immich()
    await _setup(hass, config_entry)
    aioclient_mock.mock_calls.clear()

    await async_get_image(hass, entity_id)

    (payload,) = _search_payloads(aioclient_mock)
    assert payload["size"] == 3
    assert set(payload["filter"]) - {"type", "visibility"} == expected_keys
    if entity_id == ALBUM:
        assert payload["filter"]["albumIds"] == {"any": [ALBUM_ID]}


async def test_skips_images_that_cannot_be_shown(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock
):
    """An image whose preview cannot be downloaded is skipped for the next one."""
    aioclient_mock.get(f"{API}/assets/asset-1/thumbnail", status=404)
    mock_immich()
    await _setup(hass, config_entry)

    image = await async_get_image(hass, RANDOM)

    assert image.content == b"bytes of asset-2"


async def test_gives_up_after_three_images(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock
):
    """A refresh tries at most the three images it asked for, then stops."""
    for asset_id in ("asset-1", "asset-2", "asset-3"):
        aioclient_mock.get(f"{API}/assets/{asset_id}/thumbnail", status=404)
    mock_immich()
    await _setup(hass, config_entry)
    aioclient_mock.mock_calls.clear()

    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, RANDOM)

    thumbnails = [
        url for _m, url, _p, _h in aioclient_mock.mock_calls if url.path.endswith("/thumbnail")
    ]
    assert len(thumbnails) == 3
    assert len(_search_payloads(aioclient_mock)) == 1


async def test_keeps_current_image_when_immich_fails(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock
):
    """When Immich fails, the entity keeps showing its current image."""
    mock_immich()
    await _setup(hass, config_entry)
    first = await async_get_image(hass, RANDOM)

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/search/random", exc=aiohttp.ClientError())
    entity = hass.data["image"].get_entity(RANDOM)
    await entity.async_update()

    assert (await async_get_image(hass, RANDOM)).content == first.content


async def test_no_matching_images(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock
):
    """When nothing matches (e.g. no recent photos), there is no image and no error."""
    mock_immich(random_ids=[])
    await _setup(hass, config_entry)

    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, RECENT)

    assert hass.states.get(RECENT) is not None


@pytest.mark.parametrize(("interval", "default"), [(10, False), (5, True)])
async def test_refresh_interval(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock, interval, default
):
    """Each entity loads a new image at the interval set in the options."""
    mock_immich()
    if not default:
        config_entry.add_to_hass(hass)
        hass.config_entries.async_update_entry(
            config_entry,
            options={CONF_WATCHED_ALBUMS: [], CONF_REFRESH_INTERVAL: interval},
        )
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    else:
        await _setup(hass, config_entry)
    aioclient_mock.mock_calls.clear()

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=interval - 1))
    await hass.async_block_till_done()
    assert _search_payloads(aioclient_mock) == []

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=interval, seconds=1))
    await hass.async_block_till_done()
    entities = len(hass.states.async_entity_ids("image"))
    assert len(_search_payloads(aioclient_mock)) == entities
    assert hass.states.get(RANDOM).attributes["media_filename"] == "asset-1.jpg"


async def test_next_image_action(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock
):
    """The next_image action loads a new image right away for the targeted entities."""
    mock_immich()
    await _setup(hass, config_entry)
    aioclient_mock.mock_calls.clear()

    await hass.services.async_call(
        "immich_images", "next_image", {"entity_id": [RANDOM, ALBUM]}, blocking=True
    )

    payloads = _search_payloads(aioclient_mock)
    assert len(payloads) == 2
    assert {"albumIds"} in [set(p["filter"]) - {"type", "visibility"} for p in payloads]
    assert hass.states.get(RANDOM).attributes["media_filename"] == "asset-1.jpg"
    assert hass.states.get(FAVORITE).attributes.get("media_filename") is None


async def test_rejected_api_key_starts_reauth(
    hass: HomeAssistant, config_entry, mock_immich, aioclient_mock
):
    """A key revoked while running asks the user for a new one and keeps the image."""
    mock_immich()
    await _setup(hass, config_entry)
    first = await async_get_image(hass, RANDOM)

    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{API}/search/random", status=401, json={"message": "Invalid API key"}, headers=JSON
    )
    await hass.data["image"].get_entity(RANDOM).async_update()
    await hass.data["image"].get_entity(RECENT).async_update()
    await hass.async_block_till_done()

    flows = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"]["source"] == "reauth"
    ]
    assert len(flows) == 1
    assert (await async_get_image(hass, RANDOM)).content == first.content
