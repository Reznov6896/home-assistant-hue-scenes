"""Room scenes: the editable scene list of the `hue-like-light-card`.

It keeps the list in Home Assistant's storage (`.storage/room_scenes`), publishes it in the
`list` attribute of `sensor.room_scenes_list` in the format the card expects (injected by
auto-entities), and provides six services: add, remove, rename, move, capture, palette. It also
loads the two JavaScript files of its www/ folder in the dashboards.

configuration.yaml (every key is optional):

    room_scenes:
      lights:            # lights saved by `capture`
        - light.living_room_1
        - light.living_room_2
      group: light.living_room_all              # never saved in a capture
      manage_select: input_select.room_scenes_manage
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import textwrap
import time
import unicodedata

import voluptuous as vol
import yaml
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.util import color as color_util
from homeassistant.util.file import write_utf8_file_atomic

DOMAIN = "room_scenes"
_LOGGER = logging.getLogger(__name__)

CONF_LIGHTS = "lights"
CONF_GROUP = "group"
CONF_MANAGE_SELECT = "manage_select"
DEFAULT_MANAGE_SELECT = "input_select.room_scenes_manage"

SENSOR_ENTITY = "sensor.room_scenes_list"
DEFAULT_ICON = "mdi:palette"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
# Up to 1.2.0 the list lived next to the code, so copying the folder over wiped it. It is now in
# .storage/; an old file found here is imported once, then renamed to `.imported` (kept as a
# backup, never read again: a lost .storage file must not bring the 1.2.0 list back).
LEGACY_DATA_PATH = os.path.join(os.path.dirname(__file__), "room_scenes.json")
IMPORTED_SUFFIX = ".imported"

TILES_SUBDIR = ("www", "scene_tiles")
PACKAGE_SUBPATH = ("packages", "room_scenes_tiles.yaml")
PRESETS_SUBPATH = ("custom_components", "scene_presets", "presets.json")
JS_FILES = ("scene-select-row.js", "hue-card-fixes.js")

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Any(
            None,
            vol.Schema({
                vol.Optional(CONF_LIGHTS): cv.entity_ids,
                vol.Optional(CONF_GROUP): cv.entity_id,
                vol.Optional(CONF_MANAGE_SELECT): cv.entity_id,
            }),
        )
    },
    extra=vol.ALLOW_EXTRA,
)

# `icon` has no default in the schemas: None means "derive from the lights"
# (solid tile for a single colour, mdi:palette otherwise).
ADD_SCHEMA = vol.Schema({
    vol.Required("entity_id"): cv.entity_id,
    vol.Optional("title"): cv.string,
    vol.Optional("icon"): cv.string,
    vol.Optional("color"): cv.string,
    vol.Optional("position"): vol.Coerce(int),
})
REMOVE_SCHEMA = vol.Schema({vol.Required("entity_id"): cv.entity_id})
RENAME_SCHEMA = vol.Schema({
    vol.Required("entity_id"): cv.entity_id,
    vol.Required("title"): cv.string,
})
MOVE_SCHEMA = vol.Schema({
    vol.Required("entity_id"): cv.entity_id,
    vol.Required("position"): vol.Coerce(int),
})
CAPTURE_SCHEMA = vol.Schema({
    vol.Required("name"): cv.string,
    vol.Optional("icon"): cv.string,
    vol.Optional("color"): cv.string,
})
PALETTE_SCHEMA = vol.Schema({vol.Required("scene"): cv.string})


# ==== SWATCH COLOUR ====
# A scene added or captured without `color` got the card's default orange icon.
# The colour is therefore derived from the lights: the DOMINANT hue of the lights that are on
# (the one with the most weight, number of lights x brightness), at full saturation, the way HA
# shows a light's colour. A single hue -> exactly that hue.
# Rejected: additive mixing, which washes multicolour scenes out (almost white). Brightness does
# not change the hue ("Red" and "Red 50 %" get the same swatch).
def _xy_of(state: dict):
    if state.get("xy_color"):
        x, y = state["xy_color"]
        return float(x), float(y)
    if state.get("hs_color"):
        return color_util.color_hs_to_xy(*[float(v) for v in state["hs_color"]])
    if state.get("rgb_color"):
        return color_util.color_RGB_to_xy(*[int(v) for v in state["rgb_color"][:3]])
    kelvin = state.get("color_temp_kelvin")
    if not kelvin and state.get("color_temp"):
        kelvin = 1_000_000 / float(state["color_temp"])
    if kelvin:
        r, g, b = color_util.color_temperature_to_rgb(float(kelvin))
        return color_util.color_RGB_to_xy(int(r), int(g), int(b))
    return None


def _swatch_color(entities: dict | None):
    """Return (colour '#rrggbb', solid) - solid=True if every light that is on has the same
    hue - or (None, None) if no light that is on has a colour."""
    groups = {}  # rounded hue -> [weight, sum x, sum y]
    for state in (entities or {}).values():
        if not isinstance(state, dict) or state.get("state") not in ("on", True):
            continue
        xy = _xy_of(state)
        if not xy or xy[1] <= 0:
            continue
        x, y = xy
        bri = float(state.get("brightness") or 255) / 255.0
        g = groups.setdefault((round(x, 2), round(y, 2)), [0.0, 0.0, 0.0])
        g[0] += bri
        g[1] += x * bri
        g[2] += y * bri
    if not groups:
        return None, None
    weight, sx, sy = max(groups.values(), key=lambda g: g[0])
    if weight <= 0:
        return None, None
    h, s = color_util.color_xy_to_hs(sx / weight, sy / weight)
    r, g, b = color_util.color_hs_to_RGB(h, s)
    return "#%02x%02x%02x" % (r, g, b), len(groups) == 1


# ==== SOLID TILE FOR A SINGLE-COLOUR SCENE ====
# Trap: `icon: mdi:circle` + `color` draws a WHITE DOT in the middle of the swatch (the card paints
# the icon white whenever the scene has no picture). Workaround: a 400x400 single-colour image,
# attached to the scene through `entity_picture`; the picture then replaces the icon.
# The image goes to www/scene_tiles/, its attachment to packages/room_scenes_tiles.yaml, a
# GENERATED file that HA merges with the `customize:` of configuration.yaml (never touched).
# Multicolour scene -> palette icon + dominant colour: no white dot.
def _write_tile(tiles_dir: str, slug: str, color: str, ours: set) -> str:
    from PIL import Image

    os.makedirs(tiles_dir, exist_ok=True)
    name = f"solid_{slug}.jpeg"
    if os.path.exists(os.path.join(tiles_dir, name)) and name not in ours:
        name = f"solid_{slug}_auto.jpeg"  # never overwrite a hand-made tile
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    Image.new("RGB", (400, 400), rgb).save(os.path.join(tiles_dir, name), "JPEG", quality=95)
    return name


def _write_package(path: str, tiles: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc = {"homeassistant": {"customize": {
        e: {"entity_picture": t["url"]} for e, t in sorted(tiles.items())}}}
    text = ("# GENERATED by custom_components/room_scenes (solid swatch tiles).\n"
            "# Do not edit by hand: rewritten on every capture or add.\n"
            + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, default_flow_style=False))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# ==== SCENES.YAML ====
class _ScenesLoader(yaml.SafeLoader):
    """Reads scenes.yaml without following `!secret` or `!include`: the tag is kept as is."""


def _keep_tag(loader, suffix, node):
    if isinstance(node, yaml.MappingNode):
        return suffix, loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return suffix, loader.construct_sequence(node, deep=True)
    return suffix, node.value


_ScenesLoader.add_multi_constructor("!", _keep_tag)


def _parse_scenes(text: str) -> list:
    scenes = yaml.load(text, Loader=_ScenesLoader)
    if scenes is None:
        return []
    if not isinstance(scenes, list) or not all(isinstance(s, dict) for s in scenes):
        raise ValueError("it is not a list of scenes")
    return scenes


def _scene_entities(path: str, scene_id: str):
    """The stored states of a scenes.yaml scene, found by its `id:`."""
    with open(path, encoding="utf-8") as f:
        for sc in _parse_scenes(f.read()):
            if str(sc.get("id")) == scene_id:
                return sc.get("entities") or {}
    return None


def _preset_colors(path: str, preset_id: str) -> list:
    """The xy colours of a scene_presets preset, from the presets.json of that integration."""
    try:
        with open(path, encoding="utf-8") as f:
            presets = json.load(f)["presets"]
    except FileNotFoundError:
        return []
    return next(([[c["x"], c["y"]] for c in p["lights"]] for p in presets if p["id"] == preset_id), [])


def _slugify(name: str) -> str:
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    n = re.sub(r"[^a-zA-Z0-9]+", "_", n).strip("_").lower()
    return n or "scene"


def _insert_scene(text: str, scene: dict) -> str:
    """`text` with `scene` added after the last one, in the layout the file already has."""
    root = yaml.compose(text, Loader=_ScenesLoader)
    if root is not None and root.flow_style:  # [{...}, {...}]
        end = root.end_mark.index - 1  # the closing bracket
        after_last = re.sub("#.*", "", text[root.value[-1].end_mark.index:end]) if root.value else ""
        comma = "" if "," in after_last or not root.value else ","
        return f"{text[:end]}{comma} {json.dumps(scene, ensure_ascii=False)}{text[end:]}"
    block = yaml.safe_dump([scene], allow_unicode=True, sort_keys=False, default_flow_style=False)
    if root is not None:
        block = textwrap.indent(block, " " * root.start_mark.column)
    block = ("\n" if text and not text.endswith("\n") else "") + "\n" + block
    return text + (block.replace("\n", "\r\n") if "\r\n" in text else block)


def _append_scene(path: str, name: str, entities: dict) -> str:
    """Add a scene to scenes.yaml, the rest of the file and its comments stay as they are.
    Return its `id`, made unique (`scene_<slug>`, then `scene_<slug>_2`...).

    The new text is parsed before anything is written: unless it holds exactly the scenes the file
    had plus the new one, the file is left alone."""
    try:
        text = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
        # HA writes `[]` when the last scene is deleted. Up to 1.3.0 a capture went after it, which
        # broke the file: without the `[]` such a file is readable again.
        without_empty = re.sub(r"^(---)?[ \t]*\[\s*\]", r"\1", text, count=1, flags=re.MULTILINE)
        try:
            scenes = _parse_scenes(text)
        except (yaml.YAMLError, ValueError):
            if without_empty == text:
                raise
            scenes, text = _parse_scenes(without_empty), without_empty
        if not scenes:
            text = without_empty

        taken = {str(s.get("id")) for s in scenes}
        base = _slugify(name)
        candidate, i = base, 1
        while f"scene_{candidate}" in taken:
            i += 1
            candidate = f"{base}_{i}"
        scene = {"id": f"scene_{candidate}", "name": name, "entities": entities}
        text = _insert_scene(text, scene)
        if _parse_scenes(text) != [*scenes, scene]:
            raise ValueError("the scene does not fit in its layout")
    except (OSError, yaml.YAMLError, ValueError) as err:
        raise HomeAssistantError(
            f"Nothing was captured and {path} was not changed: {err}") from err
    write_utf8_file_atomic(os.path.realpath(path), text)
    return scene["id"]


def _read_legacy() -> dict | None:
    path = LEGACY_DATA_PATH
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as err:
        raise HomeAssistantError(f"room_scenes: cannot read the old list {path}: {err}") from err
    if not isinstance(data, dict):
        raise HomeAssistantError(
            f"room_scenes: the old list {path} is not a JSON object ({type(data).__name__})")
    return data


def _retire_legacy() -> str:
    target = LEGACY_DATA_PATH + IMPORTED_SUFFIX
    os.replace(LEGACY_DATA_PATH, target)
    return target


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    conf = config.get(DOMAIN) or {}
    manage_select = conf.get(CONF_MANAGE_SELECT, DEFAULT_MANAGE_SELECT)
    group = conf.get(CONF_GROUP)
    scenes_yaml = hass.config.path("scenes.yaml")
    tiles_dir = hass.config.path(*TILES_SUBDIR)
    package_path = hass.config.path(*PACKAGE_SUBPATH)

    store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    data = await store.async_load()
    if data is None:
        data = await hass.async_add_executor_job(_read_legacy) or {}
        if data:
            await store.async_save(data)
            kept = await hass.async_add_executor_job(_retire_legacy)
            _LOGGER.info("room_scenes: list imported into .storage, old file kept as %s", kept)
    data.setdefault("scenes", [])
    data.setdefault("lights", [])  # only the lights imported from an old room_scenes.json
    data.setdefault("tiles", {})  # entity_id -> {"file", "url", "color"} (tiles generated here)
    # `lights:` from configuration.yaml is never stored: remove it and capture falls back to the
    # imported lights (none on a fresh install).
    lights = list(conf.get(CONF_LIGHTS, data["lights"]))
    scenes_yaml_lock = asyncio.Lock()

    # The two JavaScript modules of the dashboards. Copies registered by hand under /local/ (up to
    # 1.3.0) may still be there: both files check that they are not loaded twice.
    if "frontend" in hass.config.components:
        folder = os.path.join(os.path.dirname(__file__), "www")
        await hass.http.async_register_static_paths(
            [StaticPathConfig(f"/{DOMAIN}/{js}", os.path.join(folder, js), False) for js in JS_FILES])
        version = (await async_get_integration(hass, DOMAIN)).version
        for js in JS_FILES:
            add_extra_js_url(hass, f"/{DOMAIN}/{js}?v={version}")

    def _single_lights() -> list:
        """The configured lights, without the groups: the `group` option, and any light that lists
        members (`entity_id`)."""
        return [eid for eid in lights if eid != group and (st := hass.states.get(eid))
                and not isinstance(st.attributes.get("entity_id"), list)]

    async def _save():
        await store.async_save(data)

    async def _entities_from_scene(entity_id: str):
        # The `id:` of a YAML scene is its unique_id in the registry (e.g. scene_red).
        ent = er.async_get(hass).async_get(entity_id)
        scene_id = ent.unique_id if ent else "scene_" + entity_id.split(".", 1)[1]
        return await hass.async_add_executor_job(_scene_entities, scenes_yaml, scene_id)

    async def _dress(entry: dict, entities=None) -> bool:
        """Give a swatch its colour, and a solid tile if it is single-colour and has no
        picture yet. Return True if `entry` changed."""
        eid = entry["entity"]
        if entities is None:
            entities = await _entities_from_scene(eid)
        color, solid = _swatch_color(entities)
        if not color:
            return False
        changed = False
        if not entry.get("color"):
            entry["color"] = color
            changed = True
        st = hass.states.get(eid)
        picture = st.attributes.get("entity_picture") if st else None
        ours = data["tiles"].get(eid)
        if solid and (not picture or ours):
            files = {t["file"] for t in data["tiles"].values()}
            name = await hass.async_add_executor_job(
                _write_tile, tiles_dir, eid.split(".", 1)[1], entry["color"], files)
            data["tiles"][eid] = {"file": name, "color": entry["color"],
                                  "url": f"/local/scene_tiles/{name}?v={int(time.time())}"}
            await hass.async_add_executor_job(_write_package, package_path, data["tiles"])
            await hass.services.async_call("homeassistant", "reload_core_config", blocking=True)
            await hass.services.async_call(
                "homeassistant", "update_entity", {"entity_id": [eid]}, blocking=True)
            _LOGGER.info("room_scenes: solid tile %s (%s) attached to %s", name, entry["color"], eid)
            changed = True
        elif not solid and entry.get("icon") in (None, "mdi:circle"):
            entry["icon"] = DEFAULT_ICON
            changed = True
        if not entry.get("icon"):
            entry["icon"] = DEFAULT_ICON
            changed = True
        return changed

    async def _catch_up(_event=None):
        # At startup (states loaded): swatch without colour, or "mdi:circle" without picture
        # (= white dot). Swatches that are already fine are never touched.
        done = []
        for s in data["scenes"]:
            st = hass.states.get(s["entity"])
            no_picture = not (st and st.attributes.get("entity_picture"))
            if s.get("color") and not (s.get("icon") == "mdi:circle" and no_picture):
                continue
            try:
                if await _dress(s):
                    done.append(f"{s['entity']}={s.get('color')}")
            except Exception as err:  # noqa: BLE001 - an unreadable scene must not block the list
                _LOGGER.warning("room_scenes: swatch of %s not processed: %s", s["entity"], err)
        if done:
            await _save()
            _publish()
            _LOGGER.info("room_scenes: swatches caught up: %s", ", ".join(done))

    def _publish():
        selected_state = hass.states.get(manage_select)
        selected_option = selected_state.state if selected_state else None

        rows = []
        for i, s in enumerate(data["scenes"]):
            select_value = f"{s['title']} || {s['entity']}"
            is_selected = selected_option == select_value
            # Custom `scene-select-row` (www/scene-select-row.js): same rendering as the native
            # scene row (picture + name + button), but the button SELECTS the scene in the
            # manage dropdown instead of activating it.
            # Rejected: `type: button`, the row loses the scene picture.
            rows.append({
                "type": "custom:scene-select-row",
                "action_name": "Select",
                "entity": s["entity"],
                "name": f"✅ {s['title']}" if is_selected else s["title"],
                "tap_action": {
                    "action": "perform-action",
                    "perform_action": "input_select.select_option",
                    "target": {"entity_id": manage_select},
                    "data": {"option": select_value},
                },
            })
            if i < len(data["scenes"]) - 1:
                rows.append({"type": "divider"})

        hass.states.async_set(
            SENSOR_ENTITY,
            "ok",
            {
                "list": data["scenes"],
                "rows": rows,
                "friendly_name": "Room scenes - list",
                "icon": "mdi:palette-swatch",
            },
            # force_update=True is required: `rows` and `list` are rebuilt from data["scenes"],
            # which the services modify in place, so the old and new states can hold the same
            # objects. Without force_update, HA sees equal attributes and drops the update, with
            # no error and no log: the UI never changes. Do not remove.
            force_update=True,
        )

    _publish()

    if hass.state is CoreState.running:
        hass.async_create_task(_catch_up())
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _catch_up)

    async def _on_selection_changed(event):
        _publish()

    async_track_state_change_event(hass, [manage_select], _on_selection_changed)

    def _index_of(entity_id: str) -> int:
        idx = next((i for i, s in enumerate(data["scenes"]) if s["entity"] == entity_id), None)
        if idx is None:
            raise ServiceValidationError(f"{entity_id} is not in the room scene list")
        return idx

    async def handle_add(call: ServiceCall):
        entity_id = call.data["entity_id"]
        title = call.data.get("title")
        icon = call.data.get("icon")
        color = call.data.get("color")
        position = call.data.get("position")

        if not entity_id.startswith("scene."):
            raise ServiceValidationError(f"{entity_id} is not a scene.* entity")
        state = hass.states.get(entity_id)
        if state is None:
            raise ServiceValidationError(f"{entity_id} does not exist")

        # Already in the list: what the call doesn't say stays as it was, place included.
        old = next((i for i, s in enumerate(data["scenes"]) if s["entity"] == entity_id), None)
        entry = {"title": state.attributes.get("friendly_name", entity_id)}
        if old is not None:
            entry = data["scenes"].pop(old)
            position = old if position is None else position
        entry = {**entry, "entity": entity_id}
        if title:
            entry["title"] = title
        if icon:
            entry["icon"] = icon
        if color:
            entry["color"] = color
        try:
            await _dress(entry)
        except Exception as err:  # noqa: BLE001 - the entry is still added, without a computed colour
            _LOGGER.warning("room_scenes: swatch of %s not dressed: %s", entity_id, err)
        entry.setdefault("icon", DEFAULT_ICON)
        if position is None or position >= len(data["scenes"]):
            data["scenes"].append(entry)
        else:
            data["scenes"].insert(max(0, position), entry)

        await _save()
        _publish()

    async def handle_remove(call: ServiceCall):
        entity_id = call.data["entity_id"]
        data["scenes"] = [s for s in data["scenes"] if s["entity"] != entity_id]
        await _save()
        _publish()

    async def handle_rename(call: ServiceCall):
        data["scenes"][_index_of(call.data["entity_id"])]["title"] = call.data["title"]
        await _save()
        _publish()

    async def handle_move(call: ServiceCall):
        entry = data["scenes"].pop(_index_of(call.data["entity_id"]))
        position = max(0, min(call.data["position"], len(data["scenes"])))
        data["scenes"].insert(position, entry)
        await _save()
        _publish()

    async def handle_capture(call: ServiceCall):
        name = call.data["name"]
        icon = call.data.get("icon")
        color = call.data.get("color")

        # The exact state of each light (on or off, white temperature or xy colour, brightness).
        entities_block = {}
        for light in _single_lights():
            st = hass.states.get(light)
            if st.state not in ("on", "off"):
                _LOGGER.warning("room_scenes: %s is %s, left out of %s", light, st.state, name)
                continue
            attrs = st.attributes
            entry = {"state": st.state}
            # A light set to a white temperature publishes the matching xy colour too. Saved as a
            # colour, the white came back through the colour channel of the lamp.
            if attrs.get("color_mode") == "color_temp" and attrs.get("color_temp_kelvin"):
                entry["color_temp_kelvin"] = attrs["color_temp_kelvin"]
            elif attrs.get("xy_color"):
                entry["xy_color"] = [round(float(v), 4) for v in attrs["xy_color"]]
            if attrs.get("brightness") is not None:
                entry["brightness"] = attrs["brightness"]
            entities_block[light] = entry
        if not entities_block:
            raise ServiceValidationError(
                "No light to capture: list them under `room_scenes: lights:` in configuration.yaml, "
                "and check that at least one is reachable")

        async with scenes_yaml_lock:
            scene_id = await hass.async_add_executor_job(
                _append_scene, scenes_yaml, name, entities_block)
        await hass.services.async_call("scene", "reload", blocking=True)

        # The entity_id comes from the scene NAME (HA's own slug, plus a suffix if it is taken),
        # not from its id: read it back from the registry.
        new_entity_id = er.async_get(hass).async_get_entity_id("scene", "homeassistant", scene_id)
        if new_entity_id is None:
            raise HomeAssistantError(
                f"Scene {scene_id} was written to scenes.yaml but not loaded: "
                "is `scene: !include scenes.yaml` in configuration.yaml?")
        entry = {"entity": new_entity_id, "title": name}
        if icon:
            entry["icon"] = icon
        if color:
            entry["color"] = color
        try:
            await _dress(entry, entities_block)
        except Exception as err:  # noqa: BLE001 - the scene is captured no matter what
            _LOGGER.warning("room_scenes: swatch of %s not dressed: %s", new_entity_id, err)
        entry.setdefault("icon", DEFAULT_ICON)
        data["scenes"].append(entry)
        await _save()
        _publish()
        _LOGGER.info("room_scenes: current light state captured as %s", new_entity_id)

    async def handle_palette(call: ServiceCall) -> dict:
        """The xy colours of a scene of scenes.yaml or of a scene_presets preset, and the lights to
        put them on. `colors` is empty when the scene is not known or has no colour."""
        scene = call.data["scene"]
        try:
            if scene.startswith("scene."):
                entities = await _entities_from_scene(scene) or {}
                colors = [[round(float(v), 4) for v in xy] for state in entities.values()
                          if isinstance(state, dict) and state.get("state") in ("on", True)
                          and (xy := _xy_of(state))]
            else:
                colors = await hass.async_add_executor_job(
                    _preset_colors, hass.config.path(*PRESETS_SUBPATH), scene)
        except (OSError, yaml.YAMLError, ValueError, KeyError, TypeError) as err:
            raise HomeAssistantError(f"The colours of {scene} could not be read: {err}") from err
        return {"colors": colors, "lights": _single_lights()}

    hass.services.async_register(DOMAIN, "add", handle_add, schema=ADD_SCHEMA)
    hass.services.async_register(DOMAIN, "remove", handle_remove, schema=REMOVE_SCHEMA)
    hass.services.async_register(DOMAIN, "rename", handle_rename, schema=RENAME_SCHEMA)
    hass.services.async_register(DOMAIN, "move", handle_move, schema=MOVE_SCHEMA)
    hass.services.async_register(DOMAIN, "capture", handle_capture, schema=CAPTURE_SCHEMA)
    hass.services.async_register(DOMAIN, "palette", handle_palette, schema=PALETTE_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)

    return True
