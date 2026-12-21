"""Tests for custom_components/room_scenes."""
import json

import pytest
import yaml
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component

import custom_components.room_scenes as rs
from custom_components.room_scenes import DOMAIN, SENSOR_ENTITY

LIGHTS = ["light.l1", "light.l2"]
GROUP = "light.all"
RED = [0.6915, 0.3083]
BLUE = [0.1532, 0.0475]

SCENES_YAML = """\
# my scenes, written by hand
- id: scene_existing
  name: Existing
  entities:
    light.l1:
      state: 'on'
      xy_color: [0.6915, 0.3083]
      brightness: 255
"""


@pytest.fixture
def config_dir(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "scenes.yaml").write_text(SCENES_YAML, encoding="utf-8")
    (tmp_path / "configuration.yaml").write_text(
        "homeassistant:\n  packages: !include_dir_named packages\nscene: !include scenes.yaml\n",
        encoding="utf-8")
    (tmp_path / "packages").mkdir()
    return tmp_path


async def _setup(hass, config_dir, conf=None):
    assert await async_setup_component(hass, "homeassistant", {})
    scenes = yaml.safe_load((config_dir / "scenes.yaml").read_text(encoding="utf-8"))
    assert await async_setup_component(hass, "scene", {"scene": scenes})
    # An OFF light publishes its colour and brightness as None.
    hass.states.async_set("light.l1", "on", {"xy_color": RED, "brightness": 255})
    hass.states.async_set("light.l2", "off", {"xy_color": None, "brightness": None})
    hass.states.async_set(GROUP, "on", {"entity_id": LIGHTS, "xy_color": RED, "brightness": 255})
    if conf is None:
        conf = {"lights": [GROUP, *LIGHTS]}
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: conf})
    await hass.async_block_till_done()


def _listed(hass):
    return hass.states.get(SENSOR_ENTITY).attributes["list"]


# ---- pure helpers ----

def test_swatch_single_hue_is_solid():
    color, solid = rs._swatch_color({
        "light.a": {"state": "on", "xy_color": RED, "brightness": 255},
        "light.b": {"state": "on", "xy_color": RED, "brightness": 40},
        "light.c": {"state": "off"},
    })
    assert solid is True
    assert color.startswith("#ff")


def test_swatch_dominant_hue_wins():
    color, solid = rs._swatch_color({
        "light.a": {"state": "on", "xy_color": BLUE, "brightness": 255},
        "light.b": {"state": "on", "xy_color": BLUE, "brightness": 255},
        "light.c": {"state": "on", "xy_color": RED, "brightness": 255},
    })
    assert solid is False
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    assert b > r and b > g


def test_swatch_no_light_on():
    assert rs._swatch_color({"light.a": {"state": "off"}}) == (None, None)
    assert rs._swatch_color(None) == (None, None)


def test_append_scene_keeps_file_and_finds_quoted_ids(tmp_path):
    path = tmp_path / "scenes.yaml"
    path.write_text("# keep me\n- id: \"scene_red\"\n  name: Red\n  entities: {}", encoding="utf-8")
    new_id = rs._append_scene(str(path), "Red", {"light.l1": {"state": "on"}})
    assert new_id == "scene_red_2"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# keep me\n- id: \"scene_red\"")
    ids = [s["id"] for s in yaml.safe_load(text)]
    assert ids == ["scene_red", "scene_red_2"]


# ---- the component in Home Assistant ----

async def test_add_move_rename_remove(hass, config_dir, hass_storage):
    await _setup(hass, config_dir)
    hass.states.async_set("scene.other", "unknown", {"friendly_name": "Other"})

    await hass.services.async_call(DOMAIN, "add", {"entity_id": "scene.existing"}, blocking=True)
    await hass.services.async_call(DOMAIN, "add", {"entity_id": "scene.other"}, blocking=True)
    listed = _listed(hass)
    assert [s["entity"] for s in listed] == ["scene.existing", "scene.other"]
    assert listed[0]["title"] == "Existing"
    assert listed[0]["color"].startswith("#ff")  # derived from the red light of the scene

    await hass.services.async_call(
        DOMAIN, "move", {"entity_id": "scene.other", "position": 0}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "rename", {"entity_id": "scene.other", "title": "Renamed"}, blocking=True)
    listed = _listed(hass)
    assert [(s["entity"], s["title"]) for s in listed] == [
        ("scene.other", "Renamed"), ("scene.existing", "Existing")]

    await hass.services.async_call(DOMAIN, "remove", {"entity_id": "scene.other"}, blocking=True)
    assert [s["entity"] for s in _listed(hass)] == ["scene.existing"]
    # Kept in Home Assistant's storage, not next to the code.
    stored = hass_storage[DOMAIN]["data"]["scenes"]
    assert [s["entity"] for s in stored] == ["scene.existing"]

    rows = hass.states.get(SENSOR_ENTITY).attributes["rows"]
    assert rows[0]["type"] == "custom:scene-select-row"
    assert rows[0]["tap_action"]["target"]["entity_id"] == "input_select.room_scenes_manage"


async def test_service_errors(hass, config_dir):
    await _setup(hass, config_dir)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "add", {"entity_id": "light.l1"}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "add", {"entity_id": "scene.nope"}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "move", {"entity_id": "scene.nope", "position": 1}, blocking=True)


async def test_capture(hass, config_dir):
    await _setup(hass, config_dir)
    # HA builds the entity_id from the NAME with its own slug: "Straße" -> scene.strasse,
    # while the scene id is scene_strae. The list must hold the real entity_id.
    await hass.services.async_call(DOMAIN, "capture", {"name": "Straße"}, blocking=True)
    await hass.async_block_till_done()

    entry = _listed(hass)[-1]
    assert entry["entity"] == "scene.strasse"
    assert hass.states.get("scene.strasse") is not None

    text = (config_dir / "scenes.yaml").read_text(encoding="utf-8")
    assert text.startswith(SCENES_YAML)  # appended, the rest of the file untouched
    captured = yaml.safe_load(text)[-1]
    assert captured["name"] == "Straße"
    # The group is left out (it lists members); the OFF light is saved without None values.
    assert captured["entities"] == {
        "light.l1": {"state": "on", "xy_color": RED, "brightness": 255},
        "light.l2": {"state": "off"},
    }

    # Single colour -> a solid tile attached through the generated package.
    assert entry["color"].startswith("#ff")
    tiles = list((config_dir / "www" / "scene_tiles").iterdir())
    assert [t.name for t in tiles] == ["solid_strasse.jpeg"]
    package = yaml.safe_load((config_dir / "packages" / "room_scenes_tiles.yaml").read_text())
    url = package["homeassistant"]["customize"]["scene.strasse"]["entity_picture"]
    assert url.startswith("/local/scene_tiles/solid_strasse.jpeg")
    assert hass.states.get("scene.strasse").attributes.get("entity_picture") == url


async def test_capture_skips_configured_group(hass, config_dir):
    hass.states.async_set("light.plain_group", "on", {"xy_color": RED})  # no member list
    await _setup(hass, config_dir, {"lights": ["light.plain_group", "light.l1"],
                                    "group": "light.plain_group"})
    await hass.services.async_call(DOMAIN, "capture", {"name": "Only one"}, blocking=True)
    captured = yaml.safe_load((config_dir / "scenes.yaml").read_text(encoding="utf-8"))[-1]
    assert list(captured["entities"]) == ["light.l1"]


async def test_capture_without_lights_fails(hass, config_dir):
    await _setup(hass, config_dir, {})
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "capture", {"name": "Empty"}, blocking=True)


LEGACY = {"scenes": [{"entity": "scene.existing", "title": "Old", "icon": "mdi:palette",
                       "color": "#ff0000"}], "lights": LIGHTS, "tiles": {}}


@pytest.fixture
def legacy(tmp_path, monkeypatch):
    path = tmp_path / "component" / "room_scenes.json"
    path.parent.mkdir()
    monkeypatch.setattr(rs, "LEGACY_DATA_PATH", str(path))
    return path


async def test_legacy_file_is_imported_then_kept_aside(hass, config_dir, legacy, hass_storage):
    legacy.write_text(json.dumps(LEGACY), encoding="utf-8")
    await _setup(hass, config_dir, {})
    assert [s["title"] for s in _listed(hass)] == ["Old"]
    assert hass_storage[DOMAIN]["data"]["lights"] == LIGHTS
    # Kept as a backup under another name, so it is never imported a second time.
    assert not legacy.exists()
    kept = legacy.with_name("room_scenes.json.imported")
    assert json.loads(kept.read_text(encoding="utf-8")) == LEGACY
    # Capture uses the imported lights when configuration.yaml has no `lights:`.
    await hass.services.async_call(DOMAIN, "capture", {"name": "From old"}, blocking=True)
    captured = yaml.safe_load((config_dir / "scenes.yaml").read_text(encoding="utf-8"))[-1]
    assert list(captured["entities"]) == LIGHTS


async def test_lost_storage_does_not_bring_the_old_list_back(hass, config_dir, legacy):
    # State after an import: only the `.imported` backup is left, and .storage is gone.
    legacy.with_name("room_scenes.json.imported").write_text(json.dumps(LEGACY), encoding="utf-8")
    await _setup(hass, config_dir, {})
    assert _listed(hass) == []


async def test_legacy_ignored_when_storage_exists(hass, config_dir, legacy, hass_storage):
    legacy.write_text(json.dumps(LEGACY), encoding="utf-8")
    hass_storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": {
        "scenes": [{"entity": "scene.existing", "title": "New", "icon": "mdi:palette"}]}}
    await _setup(hass, config_dir, {})
    assert [s["title"] for s in _listed(hass)] == ["New"]
    assert json.loads(legacy.read_text(encoding="utf-8")) == LEGACY  # untouched


@pytest.mark.parametrize(("content", "message"), [
    ("{not json", "cannot read the old list"),
    ("[1, 2]", "is not a JSON object"),
])
async def test_bad_legacy_file_is_named(hass, config_dir, legacy, caplog, content, message):
    legacy.write_text(content, encoding="utf-8")
    assert await async_setup_component(hass, "homeassistant", {})
    assert not await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    assert message in caplog.text
    assert str(legacy) in caplog.text


async def test_yaml_lights_are_not_stored(hass, config_dir, hass_storage):
    await _setup(hass, config_dir)
    await hass.services.async_call(DOMAIN, "add", {"entity_id": "scene.existing"}, blocking=True)
    assert hass_storage[DOMAIN]["data"]["lights"] == []
