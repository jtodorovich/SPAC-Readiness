"""Demo data for pilot mode: a made up roster with three weeks of history.
Names come from the team profile and are fictional. Nothing here describes real players."""
import json
import random
from collections import Counter
from datetime import timedelta

import db
import engine
import services
import team_profile


def seed(today, days=21):
    prof = team_profile.load()
    sport = team_profile.sport()
    demo = prof.get("demo", {})
    names, positions = demo["names"], demo["positions"]
    classes = prof["roster"]["classes"]
    rnd = random.Random(42)
    db.wipe_all()
    for i, n in enumerate(names):
        db.add_player(n, positions[i % len(positions)], classes[i % len(classes)])
    players = db.players_df()

    for d, label in sport.demo_schedule(rnd, today, days, demo.get("opponents", ["vs Opponent"])):
        db.add_event(d, "Match", label)
    for e in demo.get("events", []):
        db.add_event(today + timedelta(days=int(e["offset"])), e["kind"], e.get("label", ""))
    sp = prof.get("special_period")
    if sp:
        db.set_setting(sp["end_setting"], (today + timedelta(days=90)).isoformat())
    db.set_setting("season_phase", "In season")
    counts = Counter(dict(services.match_counts()))

    # The first middle blocker (volleyball) gets a jump spike so the flag shows on the dashboard
    spike_id = None
    mb = players[players["position"] == "Middle Blocker"]
    if not mb.empty:
        spike_id = int(mb.iloc[0]["id"])

    outside = prof.get("life", {}).get("outside_load_kind", "Outside activity")
    rows = {t: [] for t in ("loads", "checkins", "minutes_played", "speed_exposures", "jumps", "jump_counts", "match_stats")}
    for _, p in players.iterrows():
        pid = int(p["id"]); starter = rnd.random() < 0.55
        jbase = rnd.uniform(26, 36)
        for k in range(days, 0, -1):
            day = today - timedelta(days=k)

            def add_load(kind, act, mins, rpe, _pid=pid, _day=day):
                rows["loads"].append(dict(player_id=_pid, day=_day, kind=kind, activity=act, minutes=mins, rpe=rpe, load=mins * rpe))
            sport.demo_history(rnd, pid, p["position"], starter, day, counts, rows, add_load,
                               spike=(pid == spike_id), today=today)
            if outside and rnd.random() < 0.08:
                add_load(outside, "Outside activity", rnd.choice([30, 45, 60]), rnd.randint(3, 6))
            if sp and p["class_year"].startswith(sp.get("class_prefix", "\0")) and rnd.random() < 0.25:
                add_load(outside, f"{sp['name']} activity", 30, 7)
            if day.weekday() == 2:
                rows["jumps"].append(dict(player_id=pid, day=day, height_cm=round(jbase + rnd.uniform(-1.2, 1.2), 1)))
            if rnd.random() < 0.88:
                vals = {k2: max(1, min(5, round(rnd.gauss(3.4, 0.7)))) for k2 in engine.WELLNESS_ITEMS}
                hrs = round(rnd.gauss(6.9, 0.8) * 2) / 2
                st_, rs = engine.assess(dict(vals, sleep_hours=hrs), None, None, None, {"factors": []}, day)
                plan = {"md": "", "out": {"headline": "Historical demo check in", "today": "", "adjust": [], "recover": [], "support": []},
                        "message": None, "factors": {"factors": []}}
                rows["checkins"].append(dict(player_id=pid, day=day, sleep_hours=hrs, pain=False, ill=False, status=st_,
                                             reasons=json.dumps(rs), message=json.dumps(plan), ai_factors="{}", **vals))
    tables = {"loads": db.loads, "checkins": db.checkins, "minutes_played": db.minutes_played, "speed_exposures": db.speed,
              "jumps": db.jumps, "jump_counts": db.jump_counts, "match_stats": db.match_stats}
    with db.get_engine().begin() as c:
        for name, rs in rows.items():
            if rs:
                c.execute(tables[name].insert(), rs)

    # Today: most players check in, a few with notes that show how notes are read
    notes = demo.get("notes", {})
    overrides = demo.get("overrides", {})
    for _, p in players.iterrows():
        n = p["name"]
        if rnd.random() < 0.2 and n not in notes and n not in overrides:
            continue
        vals = {k2: max(1, min(5, round(rnd.gauss(3.5, 0.6)))) for k2 in engine.WELLNESS_ITEMS}
        vals.update(sleep_hours=round(rnd.gauss(7.0, 0.6) * 2) / 2, pain=False, pain_location="", pain_level=None, ill=False,
                    note=notes.get(n, ""))
        vals.update(overrides.get(n, {}))
        services.process_checkin(p.to_dict(), today, vals, use_ai=False)
