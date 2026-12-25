"""Tests for custom_components/room_scenes."""
import json

import pytest
import yaml
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service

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


@pytest.mark.parametrize("empty", ["[]\n", "[]", "[  # none yet\n]\n", "# my scenes\n[]  # none left\n", "", "# my scenes\n"])
def test_append_scene_to_an_empty_list(tmp_path, empty):
    # Home Assistant writes `[]` when the last scene is deleted in the UI.
    path = tmp_path / "scenes.yaml"
    path.write_text(empty, encoding="utf-8")
    rs._append_scene(str(path), "Red", {"light.l1": {"state": "on"}})
    text = path.read_text(encoding="utf-8")
    assert [s["id"] for s in yaml.safe_load(text)] == ["scene_red"]
    assert text.startswith("# my scenes\n") == empty.startswith("# my scenes\n")


SCENE = {"id": "scene_red", "name": "Red", "entities": {"light.l1": {"state": "on", "xy_color": RED}}}


@pytest.mark.parametrize("text", [
    "  - id: one\n    name: One\n    entities:\n      light.l1: {state: 'on'}\n",  # indented list
    "# top\n- id: one\n  name: One",                                                # no final newline
    "[{id: one, name: One}]\n",                                                     # flow style
    "[\n  {id: one, name: One},\n  {id: two, name: Two},  # last, for now\n]\n",
    "---\n- id: one\n  name: One\n",
    "- id: one\n  name: !secret scene_name\n",
], ids=["indented", "no-final-newline", "flow", "flow-trailing-comma", "document-start", "secret"])
def test_append_scene_follows_the_layout_of_the_file(tmp_path, text):
    path = tmp_path / "scenes.yaml"
    path.write_text(text, encoding="utf-8")
    before = rs._parse_scenes(text)
    rs._append_scene(str(path), "Red", SCENE["entities"])
    after = path.read_text(encoding="utf-8")
    assert rs._parse_scenes(after) == [*before, SCENE]
    assert after.startswith(text.rstrip("]\n"))  # nothing before the new scene has moved


def test_append_scene_keeps_windows_line_endings(tmp_path):
    path = tmp_path / "scenes.yaml"
    path.write_bytes(b"- id: one\r\n  name: One\r\n")
    rs._append_scene(str(path), "Red", SCENE["entities"])
    data = path.read_bytes()
    assert data.startswith(b"- id: one\r\n  name: One\r\n")
    assert data.count(b"\n") == data.count(b"\r\n")
    assert len(yaml.safe_load(data)) == 2


def test_append_scene_repairs_a_file_broken_by_1_3_0(tmp_path):
    path = tmp_path / "scenes.yaml"
    path.write_text("[]\n\n- id: scene_red\n  name: Red\n  entities: {}\n", encoding="utf-8")
    rs._append_scene(str(path), "Red", SCENE["entities"])
    ids = [s["id"] for s in yaml.safe_load(path.read_text(encoding="utf-8"))]
    assert ids == ["scene_red", "scene_red_2"]


@pytest.mark.parametrize("text", [
    "- id: one\n  name: [broken\n",
    "one:\n  name: not a list\n",
    "!include_dir_merge_list scenes\n",
    "- just text\n",
    "- id: one\n  name: One\n...\n",
], ids=["invalid", "mapping", "include", "not-a-scene", "document-end"])
def test_append_scene_leaves_a_file_it_cannot_extend(tmp_path, text):
    path = tmp_path / "scenes.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(HomeAssistantError, match="Nothing was captured and .* was not changed"):
        rs._append_scene(str(path), "Red", SCENE["entities"])
    assert path.read_text(encoding="utf-8") == text
    assert list(tmp_path.iterdir()) == [path]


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

    # Adding it again keeps the title, the icon, the colour and the place.
    before = [dict(s) for s in _listed(hass)]
    await hass.services.async_call(DOMAIN, "add", {"entity_id": "scene.other"}, blocking=True)
    assert _listed(hass) == before
    await hass.services.async_call(
        DOMAIN, "add", {"entity_id": "scene.other", "icon": "mdi:sofa", "position": 1}, blocking=True)
    assert [(s["entity"], s["title"]) for s in _listed(hass)] == [
        ("scene.existing", "Existing"), ("scene.other", "Renamed")]
    assert _listed(hass)[1]["icon"] == "mdi:sofa"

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


WHITE = {"color_mode": "color_temp", "color_temp_kelvin": 2700, "xy_color": [0.526, 0.387], "brightness": 180}


async def test_capture_keeps_a_white_as_a_temperature(hass, config_dir):
    """A light set to a temperature publishes the matching xy colour too: that one must not be saved."""
    await _setup(hass, config_dir)
    hass.states.async_set("light.l1", "on", WHITE)
    hass.states.async_set("light.l2", "on", {
        "color_mode": "xy", "color_temp_kelvin": None, "xy_color": BLUE, "brightness": 90})
    await hass.services.async_call(DOMAIN, "capture", {"name": "Mixed"}, blocking=True)
    await hass.async_block_till_done()
    captured = yaml.safe_load((config_dir / "scenes.yaml").read_text(encoding="utf-8"))[-1]
    assert captured["entities"] == {
        "light.l1": {"state": "on", "color_temp_kelvin": 2700, "brightness": 180},
        "light.l2": {"state": "on", "xy_color": BLUE, "brightness": 90},
    }

    # Recalled as a white and as a colour. Shuffle and Fade still get two colours out of it.
    calls = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.l1", "on", {"color_mode": "xy", "xy_color": RED, "brightness": 255})
    hass.states.async_set("light.l2", "off", {})
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.mixed"}, blocking=True)
    sent = {c.data["entity_id"]: {k: v for k, v in c.data.items() if k != "entity_id"} for c in calls}
    assert sent == {"light.l1": {"color_temp_kelvin": 2700, "brightness": 180},
                    "light.l2": {"xy_color": BLUE, "brightness": 90}}
    palette = await hass.services.async_call(
        DOMAIN, "palette", {"scene": "scene.mixed"}, blocking=True, return_response=True)
    assert len(palette["colors"]) == 2 and BLUE in palette["colors"]


async def test_scene_captured_before_1_4_is_recalled_as_it_was(hass, config_dir):
    """Older captures hold a white as xy_color. They stay valid, and nothing rewrites them."""
    old = SCENES_YAML + """\
- id: scene_old_white
  name: Old white
  entities:
    light.l1:
      state: 'on'
      xy_color: [0.526, 0.387]
      brightness: 180
"""
    (config_dir / "scenes.yaml").write_text(old, encoding="utf-8")
    await _setup(hass, config_dir)
    calls = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.old_white"}, blocking=True)
    assert [dict(c.data) for c in calls] == [
        {"entity_id": "light.l1", "xy_color": [0.526, 0.387], "brightness": 180}]
    palette = await hass.services.async_call(
        DOMAIN, "palette", {"scene": "scene.old_white"}, blocking=True, return_response=True)
    assert palette["colors"] == [[0.526, 0.387]]
    assert (config_dir / "scenes.yaml").read_text(encoding="utf-8") == old


async def test_capture_skips_configured_group(hass, config_dir):
    hass.states.async_set("light.plain_group", "on", {"xy_color": RED})  # no member list
    await _setup(hass, config_dir, {"lights": ["light.plain_group", "light.l1"],
                                    "group": "light.plain_group"})
    await hass.services.async_call(DOMAIN, "capture", {"name": "Only one"}, blocking=True)
    captured = yaml.safe_load((config_dir / "scenes.yaml").read_text(encoding="utf-8"))[-1]
    assert list(captured["entities"]) == ["light.l1"]


async def test_capture_skips_unreachable_lights(hass, config_dir, caplog):
    await _setup(hass, config_dir)
    hass.states.async_set("light.l2", "unavailable")
    await hass.services.async_call(DOMAIN, "capture", {"name": "One left"}, blocking=True)
    captured = yaml.safe_load((config_dir / "scenes.yaml").read_text(encoding="utf-8"))[-1]
    assert list(captured["entities"]) == ["light.l1"]
    assert "light.l2 is unavailable, left out of One left" in caplog.text


async def test_capture_with_every_light_unreachable_fails(hass, config_dir):
    await _setup(hass, config_dir)
    for light in LIGHTS:
        hass.states.async_set(light, "unavailable")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "capture", {"name": "Nothing"}, blocking=True)
    assert (config_dir / "scenes.yaml").read_text(encoding="utf-8") == SCENES_YAML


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


# ---- colours of a scene, for Shuffle and Fade ----

PRESETS = {"categories": [], "presets": [
    {"id": "a6ba3a6e", "name": "Two", "bri": 120, "lights": [{"x": 0.1532, "y": 0.0476}, {"x": 0.3557, "y": 0.3352}]}]}


@pytest.fixture
def presets(config_dir):
    folder = config_dir / "custom_components" / "scene_presets"
    folder.mkdir(parents=True)
    (folder / "presets.json").write_text(json.dumps(PRESETS), encoding="utf-8")


async def _palette(hass, scene):
    return await hass.services.async_call(
        DOMAIN, "palette", {"scene": scene}, blocking=True, return_response=True)


async def test_palette(hass, config_dir, presets):
    await _setup(hass, config_dir)
    # The group is left out: it lists its members.
    assert await _palette(hass, "scene.existing") == {"colors": [RED], "lights": LIGHTS}
    assert (await _palette(hass, "a6ba3a6e"))["colors"] == [[0.1532, 0.0476], [0.3557, 0.3352]]
    for unknown in ("scene.from_another_integration", "no-such-preset", "unknown"):
        assert (await _palette(hass, unknown))["colors"] == []


async def test_palette_without_scene_presets(hass, config_dir):
    await _setup(hass, config_dir)
    assert (await _palette(hass, "a6ba3a6e"))["colors"] == []


# ---- JavaScript files ----

async def test_js_files_are_served_and_loaded(hass, config_dir, hass_client_no_auth):
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")  # its page is not needed here, only its list of modules
    hass.data[DATA_EXTRA_MODULE_URL] = loaded = set()
    await _setup(hass, config_dir)
    client = await hass_client_no_auth()
    assert len(loaded) == 2
    for url in loaded:
        answer = await client.get(url)
        assert answer.status == 200
        assert "customElements" in await answer.text()
