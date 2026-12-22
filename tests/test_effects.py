"""Shuffle and Fade of examples/effects-package.yaml, run in a Home Assistant test instance."""
import asyncio
from pathlib import Path

import pytest
import yaml
from homeassistant.core import SupportsResponse
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service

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
