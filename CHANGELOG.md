# Changelog

## 1.4.0

- Capture can no longer break `scenes.yaml`. It follows the layout of the file (indented, `[{...}]`, empty), reads the result back before replacing the file, and writes nothing if something is off. Files broken by an older capture after a `[]` are repaired by the next one.
- A light that is unreachable is left out of a captured scene instead of being saved as `unavailable`.
- A light set to a white temperature is captured as that temperature. It was saved as the matching colour. Scenes captured before still work as they are, capture them again to get the temperature.
- Shuffle and Fade work with every captured scene and gallery preset. The example package only had two palettes, and any other scene turned the lights white. The colours come from the new `room_scenes.palette` action.
- Fade stops when the lights are turned off (sleep timer, dimmer, on/off tile). It used to turn them back on. A light you turn off by hand stays off.
- Fade no longer shows as active after a restart, and its interval and transition are kept. They used to go back to 10 s and 2 s. A new install starts at the minimum (3 s and 0.5 s).
- Management panel: a renamed scene stays selected, nothing is selected after a removal, and a scene made in Home Assistant shows up in the Add dropdown right away.
- A new install gets `light.living_room_all` from `scene-list-package.yaml`, the entity the views, the sleep timer and the dimmer use. Before, Home Assistant named it `light.living_room_all_lights`.
- Adding a scene that is already in the list keeps its title, icon and place.
- Colour circles: picks the recorder has purged stay in the circles, and the script works on installations with thousands of entities.
- Dimmer: the cycle of the Up and Down buttons works in a container started without a time zone. It could stay on the first step or never go back to it.
- Dimmer: the lights come from the group, they are no longer listed four times in `dimmer-package.yaml`.
- `examples/scenes-view.yaml` has the whole gallery, 146 presets in 23 categories. It only had two. `scripts/build_gallery.py` writes it.
- A tap on the name of a gallery card applies the preset too, it did nothing.
- Needs Home Assistant 2026.12, the version it is tested on.
- The two JavaScript files come with the component, nothing to copy or register any more.

When you update from 1.3.0:

- Remove the two dashboard resources `/local/scene-select-row.js` and `/local/hue-card-fixes.js` and their files in `www/`. If you leave them, everything still works.
- Copy `examples/effects-package.yaml` and `examples/scene-list-package.yaml` again. Your own copies keep working, without the Fade and dropdown fixes. Same for `examples/dimmer-package.yaml` if you use it, with the address of your dimmer put back. Home Assistant keeps the entity ID your light group already has: if it is `light.living_room_all_lights`, rename it to `light.living_room_all` (Settings > Devices & services > Entities). The new `effects-package.yaml` takes its lights from `room_scenes: lights:` in `configuration.yaml` and no longer needs `sensor.scene_palettes`.

## 1.3.0

- The scene list lives in `.storage/room_scenes`. An existing `room_scenes.json` is imported once and kept as `room_scenes.json.imported`.
- New options under `room_scenes:` in `configuration.yaml`: `lights`, `group`, `manage_select`.
- Capture works when a light is off and uses the entity_id Home Assistant created.
- Scenes view: phone layout, taller room card.
- Can be added to HACS as a custom repository.

## 1.2.0

- The colour circles of a light's dialog follow your last 8 picked colours (optional script and package).

## 1.1.0

- Scenes page: the settings and management panels open from tiles.
- New lights view.

## 1.0.0

- First release.
