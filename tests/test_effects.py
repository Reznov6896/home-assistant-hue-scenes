"""Shuffle and Fade of examples/effects-package.yaml, run in a Home Assistant test instance."""
import asyncio
from pathlib import Path

import pytest
import yaml
from homeassistant.core import CoreState, State, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service, mock_restore_cache

PACKAGE = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "examples" / "effects-package.yaml").read_text(encoding="utf-8"))
COLORS = [[0.6915, 0.3083], [0.1532, 0.0476]]
LIGHTS = ["light.a", "light.b", "light.c"]
KNOWN = {"scene.sunset": COLORS, "preset-1": COLORS[:1]}


@pytest.fixture
async def turned_on(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)

    async def palette(call):
        return {"colors": KNOWN.get(call.data["scene"], []), "lights": LIGHTS}

    hass.services.async_register("room_scenes", "palette", palette, supports_response=SupportsResponse.ONLY)
    calls = async_mock_service(hass, "light", "turn_on")
    for domain in ("input_boolean", "input_number", "input_text", "script"):
        assert await async_setup_component(hass, domain, {domain: PACKAGE[domain]})
    return calls


async def _shuffle(hass, scene):
    hass.states.async_set("input_text.last_applied_scene", scene)
    await hass.services.async_call("script", "shuffle_colors", blocking=True)
    await hass.async_block_till_done()


async def test_shuffle_spreads_the_colours_of_the_scene(hass, turned_on):
    await _shuffle(hass, "scene.sunset")
    assert [c.data["entity_id"] for c in turned_on] == [[light] for light in LIGHTS]
    used = [list(c.data["xy_color"]) for c in turned_on]
    assert used in ([COLORS[0], COLORS[1], COLORS[0]], [COLORS[1], COLORS[0], COLORS[1]])
    await _shuffle(hass, "preset-1")
    assert [list(c.data["xy_color"]) for c in turned_on[3:]] == COLORS[:1] * 3


async def test_a_scene_without_known_colours_leaves_the_lights_alone(hass, turned_on):
    await _shuffle(hass, "scene.other")
    assert turned_on == []
    await hass.services.async_call("script", "fade_toggle", blocking=True)
    await hass.async_block_till_done()
    assert turned_on == []
    assert hass.states.get("input_boolean.fade_active").state == "off"


async def test_fade_runs_until_it_is_turned_off(hass, turned_on):
    hass.states.async_set("input_text.last_applied_scene", "scene.sunset")
    await hass.services.async_call("script", "fade_toggle", blocking=True)
    await asyncio.sleep(0.1)  # the loop then waits for the interval
    assert hass.states.get("input_boolean.fade_active").state == "on"
    assert len(turned_on) == len(LIGHTS)
    await hass.services.async_call("script", "fade_toggle", blocking=True)
    assert hass.states.get("input_boolean.fade_active").state == "off"
    await hass.services.async_call("script", "turn_off", {"entity_id": "script.fade_loop"}, blocking=True)


async def _fade_with(hass, turned_on, states):
    """One round of Fade, then the lights take `states`. Returns the lights of the next round."""
    hass.states.async_set("input_text.last_applied_scene", "scene.sunset")
    hass.states.async_set("input_number.fade_interval", "0.2")
    await hass.services.async_call("script", "fade_toggle", blocking=True)
    await asyncio.sleep(0.1)
    assert len(turned_on) == len(LIGHTS)  # the first round turns every light on
    for light, state in zip(LIGHTS, states, strict=True):
        hass.states.async_set(light, state)
    await asyncio.sleep(0.2)
    return [c.data["entity_id"][0] for c in turned_on[len(LIGHTS):]]


async def test_fade_stops_when_the_lights_are_turned_off(hass, turned_on):
    assert await _fade_with(hass, turned_on, ["off", "off", "unavailable"]) == []
    assert hass.states.get("input_boolean.fade_active").state == "off"
    assert hass.states.get("script.fade_loop").state == "off"


async def test_fade_leaves_a_light_turned_off_by_hand(hass, turned_on):
    assert await _fade_with(hass, turned_on, ["on", "off", "on"]) == ["light.a", "light.c"]
    await hass.services.async_call("script", "turn_off", {"entity_id": "script.fade_loop"}, blocking=True)


async def test_fade_is_off_after_a_restart(hass):
    """The loop doesn't survive a restart: the tile must not say it is running."""
    mock_restore_cache(hass, [State("input_boolean.fade_active", "on")])
    hass.set_state(CoreState.starting)
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": PACKAGE["input_boolean"]})
    assert hass.states.get("input_boolean.fade_active").state == "off"


async def test_fade_is_off_when_the_colours_cannot_be_read(hass, turned_on):
    async def broken(call):
        raise HomeAssistantError("scenes.yaml could not be read")

    hass.services.async_register("room_scenes", "palette", broken, supports_response=SupportsResponse.ONLY)
    await hass.services.async_call("script", "fade_toggle", blocking=True)
    await hass.async_block_till_done()
    assert turned_on == []
    assert hass.states.get("input_boolean.fade_active").state == "off"
