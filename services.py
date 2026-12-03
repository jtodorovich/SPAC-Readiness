"""Glue between the database, the rules engine, the sport module, and the AI layer."""
import json
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import ai
import db
import engine
import team_profile


def secret(name, default=None):
    return team_profile._secret(name, default)


def today():
    """Today's date in the team's time zone (from the profile, or the TEAM_TIMEZONE secret)."""
    tz = secret("TEAM_TIMEZONE") or team_profile.get("team.timezone", "America/New_York")
    return datetime.now(ZoneInfo(tz)).date()


def pilot_mode():
    return str(secret("PILOT_MODE", "true")).lower() in ("true", "1", "yes")


def special_period_active(day):
    """True until the end date the coach enters in Settings (for example VMI's Breakout date)."""
    sp = team_profile.get("special_period")
    if not sp:
        return False
    b = db.get_setting(sp.get("end_setting", "special_period_end"))
    if not b:
        return False
    try:
        return day < date.fromisoformat(b)
    except ValueError:
        return False


def match_counts():
    """{day: number of matches that day}. Tournament days can hold two or three matches."""
    ev = db.events_df()
    if ev.empty:
        return {}
    return dict(Counter(ev[ev["kind"] == "Match"]["day"]))


def match_days():
    return list(match_counts())


def is_day_off(day):
    ev = db.events_df()
    return (not ev.empty) and bool(((ev["day"] == day) & (ev["kind"] == "Day off")).any())


def md_for(day, sport=None):
    sport = sport or team_profile.sport()
    md, detail = sport.md_label(day, match_days())
    if md != "MD" and is_day_off(day):
        return "DAYOFF", detail
    return md, detail


def season_phase():
    return db.get_setting("season_phase", "In season")


def player_context(pid, day):
    hist = db.checkins_df(pid, day - timedelta(days=35))
    loads = db.loads_df(pid, day - timedelta(days=21))
    j = db.jumps_df()
    j = j[j["player_id"] == pid] if not j.empty else j
    prior = hist[hist["day"] == day - timedelta(days=1)]
    prior = prior.iloc[-1].to_dict() if not prior.empty else None
    return hist, loads, j, prior


def process_checkin(player, day, values, use_ai=True):
    """Translate the note, apply the rules, build the plan, and save it.
    values: dict with the wellness items, sleep_hours, pain, pain_location, pain_level, ill, note."""
    prof = team_profile.load()
    sport = team_profile.sport()
    pid = player["id"]
    note = (values.get("note") or "").strip()
    if not note:
        factors = {"factors": [], "safety": "none", "extra_load": None, "summary": ""}
    else:
        factors = ai.interpret_note(note) if use_ai else ai._fallback(note)

    # A note that describes physical activity outside team sessions becomes a logged load
    kind = prof.get("life", {}).get("outside_load_kind", "Outside activity")
    extra = factors.get("extra_load")
    db.delete_note_loads(pid, day)
    if extra and isinstance(extra, dict):
        try:
            mins = max(5, min(300, int(extra.get("minutes", 0))))
            rpe = max(1, min(10, int(extra.get("rpe", 5))))
            db.add_load(pid, day, kind, f"From note: {str(extra.get('activity', 'activity'))[:60]}", mins, rpe)
        except Exception:
            pass

    hist, loads, jumps, prior = player_context(pid, day)
    counts = match_counts()
    ctx = sport.load_context(pid, day, counts)
    checkin = dict(values)
    status, reasons = engine.assess(checkin, hist, loads, jumps, factors, day, prior, extra=sport.assess_extra(ctx, day))
    md, _ = md_for(day, sport)
    status, out = engine.recommendations(status, reasons, factors, checkin, player, md, ctx, day, loads,
                                         special_period_active(day), prof, sport)
    msg = ai.player_message(status, out, note) if use_ai and (note or status != "GREEN") else None
    plan = {"md": md, "out": out, "message": msg, "factors": factors}
    db.save_checkin(pid, day,
                    fatigue=values["fatigue"], sleep_quality=values["sleep_quality"], soreness=values["soreness"],
                    stress=values["stress"], mood=values["mood"], sleep_hours=values.get("sleep_hours"),
                    pain=bool(values.get("pain")), pain_location=values.get("pain_location") or None,
                    pain_level=values.get("pain_level") if values.get("pain") else None, ill=bool(values.get("ill")),
                    note=note or None, ai_factors=factors, status=status, reasons=reasons, message=json.dumps(plan))
    return status, reasons, plan


def team_hours(day, sport=None):
    """Estimate countable team hours for the week (Sunday to Saturday) holding `day`, and the days with no
    team activity in the last 7 days. Uses sessions the coaches logged for the team, plus 3 hours per match day."""
    sport = sport or team_profile.sport()
    start = day - timedelta(days=(day.weekday() + 1) % 7)  # Sunday
    loads = db.loads_df(since=start - timedelta(days=7))
    hours_per_comp = float(team_profile.get("ncaa.competition_day_hours", 3))
    mdays = set(match_days())
    team_kinds = [k for k in sport.TEAM_SESSION_KINDS if k != "Match"]

    def day_hours(d):
        if d in mdays:
            return hours_per_comp
        if loads.empty:
            return 0.0
        t = loads[(loads["day"] == d) & (loads["kind"].isin(team_kinds)) & (loads["activity"].str.startswith("Team"))]
        if t.empty:
            return 0.0
        return float(t.groupby("player_id")["minutes"].sum().max()) / 60.0

    week = [(start + timedelta(days=i)) for i in range(7) if start + timedelta(days=i) <= day]
    hours = sum(day_hours(d) for d in week)
    last7 = [day - timedelta(days=i) for i in range(7)]
    days_off = sum(1 for d in last7 if day_hours(d) == 0)
    return round(hours, 1), days_off, start
