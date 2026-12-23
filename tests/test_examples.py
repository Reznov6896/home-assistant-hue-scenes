"""The examples are real Home Assistant configuration: check them the way HA does."""
import json
import re
import shutil
from pathlib import Path

import pytest
import yaml
from homeassistant.helpers.check_config import async_check_ha_config_file
from homeassistant.setup import async_setup_component

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ["scene-list-package", "management-package", "effects-package",
            "dimmer-package", "favorite-colors-package"]


@pytest.mark.parametrize("path", sorted((ROOT / "examples").glob("*.yaml")), ids=lambda p: p.name)
def test_example_is_valid_yaml(path):
    assert yaml.safe_load(path.read_text(encoding="utf-8"))


async def test_packages_pass_check_config(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "packages").mkdir()
    for name in PACKAGES:
        shutil.copy(ROOT / "examples" / f"{name}.yaml",
                    tmp_path / "packages" / f"{name.replace('-', '_')}.yaml")
    (tmp_path / "scenes.yaml").write_text("[]\n", encoding="utf-8")
    (tmp_path / "configuration.yaml").write_text(
        "homeassistant:\n"
        "  packages: !include_dir_named packages\n"
        "scene: !include scenes.yaml\n"
        "room_scenes:\n"
        "  group: light.living_room_all\n"
        "  lights:\n"
        "    - light.living_room_1\n"
        "    - light.living_room_2\n",
        encoding="utf-8")
    res = await async_check_ha_config_file(hass)
    assert not res.errors, [str(e) for e in res.errors]
    assert not res.warnings, [str(w) for w in res.warnings]
    for domain in ("automation", "script", "input_boolean", "input_number", "input_select",
                   "input_text", "input_datetime", "shell_command", "room_scenes"):
        assert domain in res, domain
    # An invalid automation or script is not an error for check_config: HA keeps it, marked.
    automations = res["automation"]
    assert len(automations) == 7
    bad = [(a.get("id"), a.validation_error) for a in automations if a.validation_status != "ok"]
    assert not bad, bad
    scripts = res["script"]
    assert len(scripts) == 11
    bad = [(k, s.validation_error) for k, s in scripts.items() if s.validation_status != "ok"]
    assert not bad, bad


def test_scene_list_counts():
    """SCENES.md and the README give the same totals, and each category holds what its heading says."""
    text = (ROOT / "SCENES.md").read_text(encoding="utf-8")
    cats = re.findall(r"^## (.+) \((\d+)\)\n\n(.+)$", text, re.MULTILINE)
    for name, count, line in cats:
        assert len(line.split(" · ")) == int(count), name
    total = sum(int(c) for _, c, _ in cats)
    assert f"The {total} gallery presets" in text
    assert f"in {len(cats)} categories" in text
    assert f"{total} presets in {len(cats)} categories" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_thumbnails_referenced_exist():
    text = (ROOT / "examples" / "scene-thumbnails.yaml").read_text(encoding="utf-8")
    for preset in re.findall(r"/assets/scene_presets/([0-9a-f-]{36})\.jpeg", text):
        assert (ROOT / "thumbnails" / "scene_presets" / f"{preset}.jpeg").exists(), preset
    for tile in re.findall(r"/local/scene_tiles/(solid_[a-z0-9_]+\.jpeg)", text):
        assert (ROOT / "thumbnails" / "solid-tiles" / tile).exists(), tile


def test_version_is_the_one_of_the_changelog():
    manifest = json.loads((ROOT / "custom_components" / "room_scenes" / "manifest.json").read_text(encoding="utf-8"))
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(r"^## (\S+)", changelog, re.MULTILINE)[1] == manifest["version"]


async def test_the_light_group_has_the_name_the_examples_use(hass):
    """Home Assistant makes the entity ID from the name: the tiles, the sleep timer and the dimmer use that ID."""
    package = yaml.safe_load((ROOT / "examples" / "scene-list-package.yaml").read_text(encoding="utf-8"))
    assert await async_setup_component(hass, "light", {"light": package["light"]})
    await hass.async_block_till_done()
    groups = {i for p in (ROOT / "examples").glob("*.yaml")
              for i in re.findall(r"\blight\.living_room_[a-z]\w*", p.read_text(encoding="utf-8"))}
    assert groups == set(hass.states.async_entity_ids("light"))
