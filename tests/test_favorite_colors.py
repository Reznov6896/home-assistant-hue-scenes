"""Tests for scripts/favorite_colors.py (no Home Assistant instance needed)."""
import importlib.util
import json
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("favorite_colors", ROOT / "scripts" / "favorite_colors.py")
fc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fc)


def _db(path, rows):
    """A minimal recorder database: rows = (seconds ago, service data dict, ctx, parent, user)."""
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, event_type TEXT);
        CREATE TABLE event_data (data_id INTEGER PRIMARY KEY, shared_data TEXT);
        CREATE TABLE events (event_id INTEGER PRIMARY KEY, event_type_id INTEGER, data_id INTEGER,
            time_fired_ts REAL, context_id_bin BLOB, context_parent_id_bin BLOB,
            context_user_id_bin BLOB);
        INSERT INTO event_types VALUES (1, 'call_service');
    """)
    now = time.time()
    for i, (ago, data, ctx, parent, user) in enumerate(rows, start=1):
        db.execute("INSERT INTO event_data VALUES (?, ?)", (i, json.dumps(data)))
        db.execute("INSERT INTO events VALUES (?, 1, ?, ?, ?, ?, ?)",
                   (i, i, now - ago, ctx, parent, user))
    db.commit()
    db.close()


def _turn_on(entity, rgb):
    return {"domain": "light", "service": "turn_on",
            "service_data": {"entity_id": entity, "rgb_color": rgb}}


def test_single_target():
    lights = {"light.a", "light.b"}
    assert fc.single_target({"entity_id": "light.a"}, lights) == "light.a"
    assert fc.single_target({"entity_id": ["light.a"]}, lights) == "light.a"
    assert fc.single_target({"entity_id": ["light.a", "light.b"]}, lights) is None
    assert fc.single_target({"entity_id": "light.other"}, lights) is None


def test_list_for_fills_with_defaults_then_whites():
    state = {"attributes": {"min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500}}
    recent = [[10, 200, 30], [250, 250, 0]]
    fav = fc.list_for(state, recent)
    assert len(fav) == fc.N
    assert fav[:2] == [{"rgb_color": [10, 200, 30]}, {"rgb_color": [250, 250, 0]}]
    assert fav[2:6] == [{"rgb_color": c} for c in fc.DEFAULT_COLOURS]
    assert fav[6:] == [{"color_temp_kelvin": 2000}, {"color_temp_kelvin": 3500}]


def test_recent_colours_only_user_picks(tmp_path):
    db = tmp_path / "home-assistant_v2.db"
    _db(db, [
        (300, _turn_on("light.a", [255, 0, 0]), b"c1", None, b"u"),      # user pick: red
        (200, _turn_on("light.a", [0, 0, 255]), b"c2", None, b"u"),      # user pick: blue
        (150, _turn_on("light.a", [0, 255, 0]), b"c3", b"p", b"u"),      # has a parent: skipped
        (100, {"domain": "scene", "service": "turn_on"}, b"c4", None, b"u"),
        (100, _turn_on("light.a", [255, 255, 255]), b"c4", None, b"u"),  # same context as a scene
        (50, _turn_on("light.a", [200, 0, 200]), b"c5", None, b"u"),     # wheel drag, first value
        (49.5, _turn_on("light.a", [120, 0, 200]), b"c6", None, b"u"),   # ... last value kept
        (40, _turn_on("light.a", [0, 200, 200]), b"c7", None, None),     # no user: ignored
    ])
    recent, read, ncol = fc.recent_colours(str(db), {"light.a"})
    assert recent == [[120, 0, 200], [0, 0, 255], [255, 0, 0]]
    assert read == 7  # the call without a user is not even read


def test_colours_purged_from_the_recorder_stay_in_the_circles():
    circles = [{"rgb_color": [120, 0, 200]}, {"rgb_color": [255, 0, 0]}, {"rgb_color": fc.DEFAULT_COLOURS[0]},
               {"color_temp_kelvin": 2000}]
    # a new pick goes first, a default circle or a white is not a pick, the same colour is not kept twice
    assert fc.with_kept([[0, 200, 0]], circles + circles) == [[0, 200, 0], [120, 0, 200], [255, 0, 0]]
    assert fc.with_kept([[251, 0, 0]], circles) == [[251, 0, 0], [120, 0, 200]]
    assert len(fc.with_kept([[i * 60, 0, 0] for i in range(4)], [{"rgb_color": [0, i * 40, 250]} for i in range(7)])) == fc.N


async def test_large_installation(aiohttp_server, socket_enabled, tmp_path, capsys):
    """Home Assistant sends every state in one message: over 4 MB with a few thousand entities."""
    async def websocket(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"type": "auth_required"})
        await ws.receive_json()
        await ws.send_json({"type": "auth_ok"})
        states = [{"entity_id": "light.a", "attributes": {}}, {"entity_id": "sensor.big", "state": "x" * 5_000_000}]
        async for msg in ws:
            ask = msg.json()
            await ws.send_json({"id": ask["id"], "success": True,
                                "result": states if ask["type"] == "get_states" else {"light.a": {"options": {}}}})
        return ws

    app = web.Application()
    app.router.add_get("/api/websocket", websocket)
    server = await aiohttp_server(app)
    db = tmp_path / "home-assistant_v2.db"
    _db(db, [(300, _turn_on("light.a", [255, 0, 0]), b"c1", None, b"u")])
    (tmp_path / "token").write_text("x", encoding="utf-8")
    args = SimpleNamespace(lights="light.a", token_file=str(tmp_path / "token"), db=str(db), reset=False, dry_run=True,
                           url=str(server.make_url("/api/websocket")).replace("http", "ws"))
    assert await fc.main(args) == 0
    assert 'DRY RUN light.a: [{"rgb_color": [255, 0, 0]}' in capsys.readouterr().out
