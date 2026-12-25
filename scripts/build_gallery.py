#!/usr/bin/env python3
"""Write the gallery of the Scenes page from the presets of the scene_presets integration.

    python3 build_gallery.py PRESETS_JSON VIEW [--light light.living_room_all]

PRESETS_JSON is /config/custom_components/scene_presets/presets.json. VIEW is a copy of
examples/scenes-view.yaml, not a whole dashboard: everything after its "# 4. Gallery" line is
rewritten, the rest stays.
"""
import argparse
import json
import re
from pathlib import Path

MARKER = "  # 4. Gallery"
ICONS = {
    "Defaults": "lightbulb-group", "Refreshing": "leaf", "Cozy": "sofa", "Party vibes": "party-popper",
    "Serenity": "meditation", "Dreamy": "cloud", "Peaceful": "waves", "Sunrise": "weather-sunset-up",
    "Luxurious": "diamond-stone", "Pure": "water", "Lush": "forest", "Futuristic": "robot",
    "Halloween": "halloween", "Winter holidays": "pine-tree", "Daily": "calendar-today", "Race Day": "flag-checkered",
    "Romantic": "heart", "Vibrant": "palette", "Wanderlust": "airplane", "Rustic": "barn",
    "Misc Additions": "shape", "Winter whisper": "snowflake", "Sports live": "stadium",
}
# Long names wrap instead of ending in "..."; on phones they get smaller type.
# Home Assistant only reacts to a tap on the picture: the name lets it through.
TITLE_STYLE = """&gallery_title
          style: |
            .title { white-space: normal !important; }
            .box { pointer-events: none; }
            @media (max-width: 600px) {
              .title { font-size: 14px !important; line-height: 17px !important; padding: 3px 0 !important; overflow-wrap: anywhere; }
            }"""


def text(name: str) -> str:
    """The name as a YAML string, quoted only when it has to be."""
    return name if re.fullmatch(r"[^\W\d][\w' ]*", name) else json.dumps(name, ensure_ascii=False)


def card(preset: dict, light: str, style: str) -> str:
    def action(extra: str = "") -> str:
        return (f"{{action: perform-action, perform_action: scene_presets.apply_preset, "
                f"data: {{preset_id: {preset['id']}{extra}, targets: {{entity_id: {light}}}}}}}")
    return f"""\
      - type: picture-glance
        title: {text(preset["name"])}
        image: /assets/scene_presets/{preset.get("img", preset["id"] + ".jpeg")}
        entities: []
        aspect_ratio: "1:1"
        grid_options: {{columns: 4}}
        card_mod: {style}
        tap_action: {action()}
        hold_action: {action(", shuffle: true")}
"""


def gallery(data: dict, light: str) -> str:
    out, style = "", TITLE_STYLE
    for category in data["categories"]:
        presets = [p for p in data["presets"] if p["categoryId"] == category["id"]]
        if not presets:
            continue
        out += f"""\
  - type: grid
    column_span: 3
    cards:
      - type: heading
        heading: {text(category["name"])}
        icon: mdi:{ICONS.get(category["name"], "palette")}
"""
        for preset in presets:
            out += card(preset, light, style)
            style = "*gallery_title"
    return out


def build(view: str, data: dict, light: str) -> str:
    found = re.search(rf"^{re.escape(MARKER)}.*\n(?:  #.*\n)*", view, re.MULTILINE)
    if not found:
        raise SystemExit(f'No "{MARKER.strip()}" line indented like in examples/scenes-view.yaml, nothing written.')
    # The sections of the view are indented: a line at the margin is another view, which would be lost.
    if re.search(r"^[^\s#]", view[found.end():], re.MULTILINE):
        raise SystemExit("Something else follows the gallery, nothing written. Give the Scenes view alone, in its own file.")
    return view[:found.end()] + gallery(data, light)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("presets", type=Path)
    parser.add_argument("view", type=Path)
    parser.add_argument("--light", default="light.living_room_all", help="light or group the presets are applied to")
    args = parser.parse_args()
    data = json.loads(args.presets.read_text(encoding="utf-8"))
    args.view.write_text(build(args.view.read_text(encoding="utf-8"), data, args.light), encoding="utf-8")
    print(f"{len(data['presets'])} presets in {len(data['categories'])} categories written to {args.view}")


if __name__ == "__main__":
    main()
