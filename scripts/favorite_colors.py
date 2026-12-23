#!/usr/bin/env python3
"""favorite_colors.py - the 8 colour circles of a light's more-info dialog follow your last picked colours.

Runs inside Home Assistant (a `shell_command`, see examples/favorite-colors-package.yaml).
Source: `light.turn_on` calls made by a user (dashboard, mobile app) with a colour, read from the
recorder database (`call_service` events). Scenes, scripts, automations and remotes have no user
in their context, so they are left out. Whites (colour temperature slider) don't count, colours only.
The recorder forgets events after `purge_keep_days` (10 by default), so colours that are already in
the circles stay there until newer picks push them out.
Until you have picked 8 colours, the list is completed with Home Assistant's default circles
(4 fixed colours, then 4 whites spread between the light's min and max colour temperature).

Usage:
  python3 favorite_colors.py --lights light.a,light.b [--dry-run | --reset]
    --lights      lights to update (a light group counts as one light)
    --token-file  file holding a long-lived access token (default /config/.favorite_colors_token;
                  the HA_TOKEN environment variable wins if set)
    --db          recorder database (default /config/home-assistant_v2.db, SQLite only)
    --url         websocket URL (default ws://localhost:8123/api/websocket)
    --dry-run     show what would be written, write nothing
    --reset       put Home Assistant's default circles back (turn the automation off first)
"""
import argparse
import asyncio
import json
import os
import sqlite3
import sys
import time

DEFAULT_COLOURS = [[127, 172, 255], [215, 150, 255], [255, 158, 243], [255, 110, 84]]
N = 8
BURST_S = 1.5      # dragging the colour wheel = one colour (the last one of the burst)
MIN_GAP = 30       # two colours closer than this (RGB distance) count as the same
DAYS = 180         # how far back to look; the recorder rarely keeps that much


def colour_rgb(sd):
    from homeassistant.util import color as cu
    if sd.get("rgb_color"):
        return [int(round(v)) for v in sd["rgb_color"][:3]]
    if sd.get("hs_color"):
        h, s = sd["hs_color"][:2]
        return list(cu.color_hs_to_RGB(float(h), float(s)))
    if sd.get("xy_color"):
        x, y = sd["xy_color"][:2]
        return list(cu.color_xy_to_RGB(float(x), float(y)))
    if sd.get("color_name"):
        return list(cu.color_name_to_rgb(str(sd["color_name"])))
    return None


def single_target(sd, lights):
    e = sd.get("entity_id")
    if isinstance(e, str):
        e = [x.strip() for x in e.split(",")]
    if not isinstance(e, list) or len(e) != 1:
        return None          # a group fanning out to its members is ignored (the group call already counts)
    return e[0] if e[0] in lights else None


def close(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=False)) ** 0.5 < MIN_GAP


def recent_colours(db_path, lights):
    db = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=20)
    q = """SELECT e.time_fired_ts, ed.shared_data, e.context_id_bin, e.context_parent_id_bin FROM events e
           JOIN event_types et ON e.event_type_id = et.event_type_id
           LEFT JOIN event_data ed ON e.data_id = ed.data_id
           WHERE et.event_type = 'call_service' AND e.context_user_id_bin IS NOT NULL
             AND e.time_fired_ts > ? ORDER BY e.time_fired_ts"""
    raw, other_ctx, read = [], set(), 0
    for t, d, ctx, parent in db.execute(q, (time.time() - DAYS * 86400,)):
        read += 1
        try:
            d = json.loads(d) if d else {}
        except ValueError:
            continue
        if d.get("domain") != "light" or d.get("service") != "turn_on":
            # a scene, script or automation started by a user: its light.turn_on calls
            # carry the SAME context, so they are left out through it
            other_ctx.add(ctx)
            continue
        raw.append((t, d.get("service_data") or {}, ctx, parent))
    db.close()
    calls, skipped = [], 0
    for t, sd, ctx, parent in raw:
        if parent is not None or ctx in other_ctx:
            skipped += 1
            continue
        if not single_target(sd, lights):
            continue
        rgb = colour_rgb(sd)
        if rgb:
            calls.append((t, rgb))
    print(f"light.turn_on calls by a user {len(raw)}, left out (scene, script, automation) {skipped}")
    # bursts: keep only the last colour of each burst
    picks = []
    for i, (t, rgb) in enumerate(calls):
        if i + 1 < len(calls) and calls[i + 1][0] - t < BURST_S:
            continue
        picks.append(rgb)
    recent = []
    for rgb in reversed(picks):
        if not any(close(rgb, r) for r in recent):
            recent.append(rgb)
        if len(recent) == N:
            break
    return recent, read, len(calls)


def with_kept(recent, current):
    """`recent`, completed with the colours already in the circles of the lights: the recorder may have purged them."""
    out = list(recent)
    for fav in current:
        c = [int(v) for v in fav.get("rgb_color") or []]
        if len(c) == 3 and c not in DEFAULT_COLOURS and not any(close(c, r) for r in out):
            out.append(c)
    return out[:N]


def list_for(state, recent):
    fav = [{"rgb_color": c} for c in recent]
    for c in DEFAULT_COLOURS:
        if len(fav) >= N:
            break
        if not any(close(c, r) for r in recent):
            fav.append({"rgb_color": c})
    a = state.get("attributes", {})
    mn, mx = a.get("min_color_temp_kelvin"), a.get("max_color_temp_kelvin")
    if mn and mx:
        step = (mx - mn) / 3
        for i in range(4):
            if len(fav) >= N:
                break
            fav.append({"color_temp_kelvin": int(round(mn + step * i))})
    return fav[:N]


async def main(args):
    import aiohttp
    lights = [x.strip() for x in args.lights.split(",") if x.strip()]
    if not lights:
        print("no light given -- nothing done")
        return 2
    tok = os.environ.get("HA_TOKEN", "")
    if not tok and os.path.exists(args.token_file):
        with open(args.token_file) as f:
            tok = f.read().strip()
    if not tok:
        print("FAILED: no token (HA_TOKEN or --token-file)")
        return 1
    recent, read, ncol = ([], 0, 0) if args.reset else recent_colours(args.db, set(lights))
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect(args.url, max_msg_size=0) as ws:  # get_states: one big message
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": tok})
            if (await ws.receive_json()).get("type") != "auth_ok":
                print("FAILED: authentication refused")
                return 1
            n = 1

            async def call(msg):
                nonlocal n
                n += 1
                msg["id"] = n
                await ws.send_json(msg)
                while True:
                    m = await ws.receive_json()
                    if m.get("id") == n:
                        return m

            states = {e["entity_id"]: e for e in (await call({"type": "get_states"}))["result"]}
            reg = (await call({"type": "config/entity_registry/get_entries", "entity_ids": lights}))["result"]
            if not args.reset:
                recent = with_kept(recent, [f for eid in lights for f in (
                    ((reg.get(eid) or {}).get("options") or {}).get("light") or {}).get("favorite_colors") or []])
            changed, errors = 0, 0
            for eid in lights:
                if eid not in states or not reg.get(eid):
                    print(f"MISSING: {eid}")
                    errors += 1
                    continue
                opt = dict(((reg[eid].get("options") or {}).get("light")) or {})
                before = opt.get("favorite_colors")
                if args.reset:
                    opt.pop("favorite_colors", None)
                    wanted = None
                else:
                    wanted = list_for(states[eid], recent)
                    opt["favorite_colors"] = wanted
                if before == wanted:
                    continue
                if args.dry_run:
                    print(f"DRY RUN {eid}: {json.dumps(wanted)}")
                    changed += 1
                    continue
                r = await call({"type": "config/entity_registry/update", "entity_id": eid,
                                "options_domain": "light", "options": opt})
                if not r.get("success"):
                    print(f"FAILED {eid}: {r.get('error')}")
                    errors += 1
                    continue
                back = (((r["result"]["entity_entry"].get("options") or {}).get("light")) or {}).get("favorite_colors")
                if back != wanted:
                    print(f"FAILED read-back {eid}")
                    errors += 1
                    continue
                changed += 1
    summary = " ".join("%d,%d,%d" % tuple(c) for c in recent) or "none"
    print(f"events read {read}, colour calls {ncol}; my colours: {summary}; lights changed {changed}/{len(lights)}; errors {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="The 8 colour circles of your lights follow your last picked colours.")
    p.add_argument("--lights", required=True)
    p.add_argument("--token-file", default="/config/.favorite_colors_token")
    p.add_argument("--db", default="/config/home-assistant_v2.db")
    p.add_argument("--url", default="ws://localhost:8123/api/websocket")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--reset", action="store_true")
    sys.exit(asyncio.run(main(p.parse_args())))
