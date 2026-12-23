"""The dropdowns of examples/scene-list-package.yaml, kept in sync with the real component."""
from pathlib import Path

import pytest
import yaml
from homeassistant.setup import async_setup_component

from custom_components.room_scenes import DOMAIN

PACKAGE = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "examples" / "scene-list-package.yaml").read_text(encoding="utf-8"))
ADD, MANAGE = "input_select.room_scenes_add_choice", "input_select.room_scenes_manage"
SCENES = "- {id: a, name: Aurora, entities: {light.l1: 'on'}}\n- {id: b, name: Beach, entities: {light.l1: 'on'}}\n"


@pytest.fixture
async def listed(hass, tmp_path):
    """Two scenes, both in the list, and the package around the component."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "scenes.yaml").write_text(SCENES, encoding="utf-8")
    (tmp_path / "configuration.yaml").write_text("scene: !include scenes.yaml\n", encoding="utf-8")
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "scene", {"scene": yaml.safe_load(SCENES)})
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    for domain in ("input_select", "automation"):
        assert await async_setup_component(hass, domain, {domain: PACKAGE[domain]})
    for scene in ("scene.aurora", "scene.beach"):
        await hass.services.async_call(DOMAIN, "add", {"entity_id": scene}, blocking=True)
    await hass.async_block_till_done()
    return tmp_path


def _options(hass, entity_id):
    return [o for o in hass.states.get(entity_id).attributes["options"] if o != "(none)"]


async def _select_beach(hass):
    await hass.services.async_call("input_select", "select_option", {
        "entity_id": MANAGE, "option": "Beach || scene.beach"}, blocking=True)
    await hass.async_block_till_done()


async def test_a_renamed_scene_stays_selected(hass, listed):
    await _select_beach(hass)
    await hass.services.async_call(DOMAIN, "rename", {"entity_id": "scene.beach", "title": "Shore"}, blocking=True)
    await hass.async_block_till_done()
    assert _options(hass, MANAGE) == ["Aurora || scene.aurora", "Shore || scene.beach"]
    assert hass.states.get(MANAGE).state == "Shore || scene.beach"


async def test_nothing_is_selected_after_a_removal(hass, listed):
    """Otherwise a second tap on Remove takes another scene out."""
    await _select_beach(hass)
    await hass.services.async_call(DOMAIN, "remove", {"entity_id": "scene.beach"}, blocking=True)
    await hass.async_block_till_done()
    assert _options(hass, MANAGE) == ["Aurora || scene.aurora"]
    assert hass.states.get(MANAGE).state == "(none)"
    assert _options(hass, ADD) == ["Beach || scene.beach"]


async def test_a_scene_made_in_home_assistant_can_be_added_right_away(hass, listed):
    (listed / "scenes.yaml").write_text(
        SCENES + "- {id: c, name: Candle, entities: {light.l1: 'on'}}\n", encoding="utf-8")
    await hass.services.async_call("scene", "reload", blocking=True)
    await hass.async_block_till_done()
    assert _options(hass, ADD) == ["Candle || scene.candle"]
