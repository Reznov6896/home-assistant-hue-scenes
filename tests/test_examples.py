"""The examples are real Home Assistant configuration: check them the way HA does."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from homeassistant.helpers.check_config import async_check_ha_config_file
from homeassistant.setup import async_setup_component

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ["scene-list-package", "management-package", "effects-package",
            "dimmer-package", "favorite-colors-package"]
# Names and IDs of scene_presets' presets.json, to check the gallery against.
PRESETS = json.loads((ROOT / "tests" / "scene_presets.json").read_text(encoding="utf-8"))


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
    example = yaml.safe_load((ROOT / "examples" / "scene-thumbnails.yaml").read_text(encoding="utf-8"))
    pictures = {e["entity_picture"] for e in example["homeassistant"]["customize"].values()}
    served = {f"/assets/scene_presets/{p['id']}.jpeg" for p in PRESETS["presets"]}
    assert len(pictures & served) == 4
    assert pictures - served == {"/local/my_scene.jpeg"}  # the example of a picture of your own


def gallery_cards(node):
    if isinstance(node, dict):
        if node.get("type") == "picture-glance":
            yield node
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            yield from gallery_cards(child)


def test_gallery_has_every_preset():
    """One card per preset, in the grid of its category, with its own image and actions."""
    view = yaml.safe_load((ROOT / "examples" / "scenes-view.yaml").read_text(encoding="utf-8"))
    name = {c["id"]: c["name"] for c in PRESETS["categories"]}
    expected = [(name[p["categoryId"]], p["name"], p["id"]) for p in PRESETS["presets"]]
    found = []
    for section in view["sections"]:
        for card in gallery_cards(section):
            tap, hold = card["tap_action"], card["hold_action"]
            preset = tap["data"]["preset_id"]
            found.append((section["cards"][0]["heading"], card["title"], preset))
            assert card["image"] == f"/assets/scene_presets/{preset}.jpeg"
            assert tap["perform_action"] == hold["perform_action"] == "scene_presets.apply_preset"
            assert hold["data"] == {**tap["data"], "shuffle": True}
            assert tap["data"]["targets"] == {"entity_id": "light.living_room_all"}
            assert ".box { pointer-events: none; }" in card["card_mod"]["style"]  # else a tap on the name does nothing
    assert len(found) == 146
    assert sorted(found) == sorted(expected)


def test_scene_list_is_the_one_of_the_gallery():
    text = (ROOT / "SCENES.md").read_text(encoding="utf-8")
    listed = {c: line.split(" · ") for c, line in re.findall(r"^## (.+) \(\d+\)\n\n(.+)$", text, re.MULTILINE)}
    assert listed == {c["name"]: [p["name"] for p in PRESETS["presets"] if p["categoryId"] == c["id"]]
                      for c in PRESETS["categories"]}


def test_build_gallery_only_rewrites_the_gallery(tmp_path):
    """Run again, the script gives the committed file back; --light only changes the gallery."""
    source = (ROOT / "examples" / "scenes-view.yaml").read_text(encoding="utf-8")
    copy = tmp_path / "view.yaml"
    copy.write_text(source, encoding="utf-8")
    run = [sys.executable, str(ROOT / "scripts" / "build_gallery.py"), str(ROOT / "tests" / "scene_presets.json"), str(copy)]
    subprocess.run(run, check=True)
    assert copy.read_text(encoding="utf-8") == source
    subprocess.run([*run, "--light", "light.bedroom"], check=True)
    head, tail = copy.read_text(encoding="utf-8").split("  # 4. Gallery")
    assert head == source.split("  # 4. Gallery")[0]
    assert "light.living_room_all" not in tail and tail.count("light.bedroom") == 2 * 146
    whole = "views:\n" + "".join(f"    {line}" if line.strip() else line for line in source.splitlines(keepends=True))
    for text in ("views: []\n",                          # no gallery
                 whole + "  - title: Another view\n",    # a whole dashboard, one view after the gallery
                 source + "another_key: true\n"):
        copy.write_text(text, encoding="utf-8")
        assert subprocess.run(run, capture_output=True).returncode
        assert copy.read_text(encoding="utf-8") == text


def test_readme_says_how_many_dimmer_addresses():
    count = (ROOT / "examples" / "dimmer-package.yaml").read_text(encoding="utf-8").count('device_ieee: "<dimmer IEEE>"')
    assert count and f"the {count} `<dimmer IEEE>`" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_same_minimum_version_everywhere():
    minimum = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))["homeassistant"].removesuffix(".0")
    assert f"Home Assistant {minimum} or newer" in (ROOT / "README.md").read_text(encoding="utf-8")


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
