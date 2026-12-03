"""Readiness rules and recommendations, shared by every team.

The traffic light rules follow Section 7.3 of the SPAC consulting plan: a wellness
score compared with each player's own 4 week baseline (McLean et al., 2010), session
RPE load (Foster et al., 2001), pain, illness, and jump tests. Each sport adds its own
checks (volleyball: jump count spikes; soccer: top speed exposure). Thresholds are
starting points: calibrate them after six to eight weeks of team data.

The AI never decides a player's status. It only translates free text into
structured factors, which these deterministic rules then apply.
"""
import json
from datetime import timedelta

import pandas as pd

import team_profile
from sports.common import focus_for, pretty_md  # noqa: F401  (pretty_md is re-exported for the screens)

WELLNESS_ITEMS = ["fatigue", "sleep_quality", "soreness", "stress", "mood"]
RANK = {"GREEN": 0, "AMBER": 1, "RED": 2}

WELLNESS_DROP = 3          # points below the player's 4 week average
LOAD_SPIKE = 1.30          # this week versus last week
LOAD_SPIKE_MIN = 600       # last week's load must reach this before the spike rule applies
MIN_BASELINE_ENTRIES = 5
LOW_WELLNESS = 12          # amber while the baseline is still building
PAIN_RED = 7               # 0 to 10 pain rating
SHORT_SLEEP_HOURS = 6.0

DAYOFF_FOCUS = ("Day off", "No team activity today. Use it for sleep, study, and food.")


def wellness_total(row):
    vals = [row.get(k) for k in WELLNESS_ITEMS]
    if any(v is None or (isinstance(v, float) and pd.isna(v)) for v in vals):
        return None
    return int(sum(vals))


def baseline(history, today):
    """Average wellness total over the previous 28 days (excluding today)."""
    if history is None or history.empty:
        return None, 0
    h = history[(history["day"] < today) & (history["day"] >= today - timedelta(days=28))].copy()
    if h.empty:
        return None, 0
    h["total"] = h[WELLNESS_ITEMS].sum(axis=1)
    return float(h["total"].mean()), int(len(h))


def weekly_loads(load_hist, today, outside_kind=None):
    """(this week, last week, outside activity this week) in load units. A week is the last 7 days."""
    if load_hist is None or load_hist.empty:
        return 0, 0, 0
    this_wk = load_hist[(load_hist["day"] > today - timedelta(days=7)) & (load_hist["day"] <= today)]
    last_wk = load_hist[(load_hist["day"] > today - timedelta(days=14)) & (load_hist["day"] <= today - timedelta(days=7))]
    outside = this_wk[this_wk["kind"] == outside_kind]["load"].sum() if outside_kind else 0
    return int(this_wk["load"].sum()), int(last_wk["load"].sum()), int(outside)


def jump_flags(jump_hist):
    """Countermovement jump test: (below once, below twice) against her own normal variation.
    Normal variation = mean minus one standard deviation of earlier tests (starting point)."""
    if jump_hist is None or len(jump_hist) < 5:
        return False, False
    j = jump_hist.sort_values("day")
    base = j.iloc[:-2]["height_cm"] if len(j) >= 6 else j.iloc[:-1]["height_cm"]
    floor = base.mean() - max(base.std(ddof=1) if len(base) > 1 else 0, 0.03 * base.mean())
    last = j.iloc[-1]["height_cm"] < floor
    prev = j.iloc[-2]["height_cm"] < floor
    return bool(last), bool(last and prev)


def assess(checkin, history, load_hist, jump_hist, factors, today, prior_checkin=None, extra=None):
    """Apply the traffic light rules. extra is a list of (level, reason) from the sport module.
    Returns (status, reasons)."""
    status = "GREEN"
    reasons = []

    def bump(level, why):
        nonlocal status
        if RANK[level] > RANK[status]:
            status = level
        reasons.append((level, why))

    total = wellness_total(checkin)
    base, n = baseline(history, today)
    jump_once, jump_twice = jump_flags(jump_hist)
    facs = factors.get("factors", []) if factors else []

    # RED rules
    if checkin.get("ill"):
        bump("RED", "Reported feeling ill")
    if checkin.get("pain") and (checkin.get("pain_level") or 0) >= PAIN_RED:
        bump("RED", f"Pain rated {checkin.get('pain_level')} of 10 ({checkin.get('pain_location') or 'location not given'})")
    for f in facs:
        if f.get("type") in ("medical_red_flag", "possible_concussion", "bone_pain") and f.get("severity", 0) >= 2:
            bump("RED", f"Note mentions: {f.get('summary')}")
    if factors and factors.get("safety") == "medical":
        bump("RED", "Note describes something the athletic trainer should see today")
    if factors and factors.get("safety") == "crisis":
        bump("AMBER", "Note suggests she may need personal support today: follow up with her directly")
    if jump_twice and total is not None and ((base is not None and total <= base - WELLNESS_DROP) or total <= LOW_WELLNESS):
        bump("RED", "Jump test below normal two times in a row with low wellness")

    # AMBER rules
    if total is not None:
        if base is not None and n >= MIN_BASELINE_ENTRIES and total <= base - WELLNESS_DROP:
            bump("AMBER", f"Wellness {total} of 25, {base - total:.0f} points below her 4 week average")
        elif (base is None or n < MIN_BASELINE_ENTRIES) and total <= LOW_WELLNESS:
            bump("AMBER", f"Wellness {total} of 25 (still building her baseline)")
    if checkin.get("soreness") is not None and checkin["soreness"] <= 2:
        bump("AMBER", "Soreness rated 1 or 2")
    if checkin.get("sleep_quality") is not None and checkin["sleep_quality"] <= 2 and prior_checkin is not None \
            and prior_checkin.get("sleep_quality") is not None and prior_checkin["sleep_quality"] <= 2:
        bump("AMBER", "Poor sleep two days in a row")
    if checkin.get("sleep_hours") is not None and checkin["sleep_hours"] < SHORT_SLEEP_HOURS:
        bump("AMBER", f"Slept {checkin['sleep_hours']:g} hours")
    if checkin.get("pain") and (checkin.get("pain_level") or 0) < PAIN_RED:
        lvl = checkin.get("pain_level") or 0
        bump("AMBER", (f"Pain rated {lvl} of 10" if lvl else "Reported pain") + f" ({checkin.get('pain_location') or 'location not given'})")
    if jump_once and not jump_twice:
        bump("AMBER", "Jump test below her normal range")
    this_wk, last_wk, _ = weekly_loads(load_hist, today)
    if last_wk >= LOAD_SPIKE_MIN and this_wk > LOAD_SPIKE * last_wk:
        bump("AMBER", f"Weekly load up {100 * (this_wk / last_wk - 1):.0f}% on last week")
    for f in facs:
        t, sev = f.get("type"), f.get("severity", 0)
        if t in ("medical_red_flag", "possible_concussion", "bone_pain") and sev < 2:
            bump("AMBER", f"Note mentions: {f.get('summary')}")
        elif t in ("sleep_loss", "illness_symptoms", "injury_pain", "extra_physical_load", "travel") and sev >= 2:
            bump("AMBER", f"Note: {f.get('summary')}")
        elif t in ("academic_stress", "emotional_stress") and sev >= 3:
            bump("AMBER", f"Note: {f.get('summary')}")
    for level, why in (extra or []):
        bump(level, why)
    return status, [{"level": lvl, "reason": r} for lvl, r in reasons]


def recommendations(status, reasons, factors, checkin, player, md, ctx, today, load_hist,
                    special_active=False, prof=None, sport=None):
    """Build the player's personalized guidance as a dict of sections."""
    prof = prof or team_profile.load()
    sport = sport or team_profile.sport()
    life = prof.get("life", {})
    at = prof["team"].get("athletic_trainer", "athletic trainer")
    focus_title, focus_text = DAYOFF_FOCUS if md == "DAYOFF" else focus_for(sport.MD_FOCUS, md)
    out = {"headline": "", "today": f"{pretty_md(md)}: {focus_title}. {focus_text}", "adjust": [], "recover": [], "support": []}

    if player.get("status") == "Injured":
        out["headline"] = f"Follow your rehabilitation plan with the {at} today."
        status = "RED" if status == "RED" else "AMBER"
    elif status == "GREEN":
        out["headline"] = "You are good to go. Train as planned."
    elif status == "AMBER" and (md in sport.DAY_OFF_LABELS or md == "DAYOFF"):
        out["headline"] = "Today is your day off: use it to recover. Your coaches will see your check in."
        out["adjust"] += ["Rest today. If you still feel this way at tomorrow's check in, your session will be modified."]
    elif status == "AMBER":
        out["headline"] = "Train today, but with a modified load."
        out["adjust"] += list(sport.AMBER_ADJUST)
    else:
        out["headline"] = f"See the {at} before you train today."
        out["adjust"] += [f"Do not start training until the {at} has assessed you."]

    types = {f.get("type"): f for f in (factors or {}).get("factors", [])}
    sev = lambda t: types.get(t, {}).get("severity", 0)  # noqa: E731
    sleep_short = (checkin.get("sleep_hours") is not None and checkin["sleep_hours"] < SHORT_SLEEP_HOURS) or sev("sleep_loss") >= 2
    if sleep_short:
        out["recover"] += list(life.get("sleep_tips", []))
    if checkin.get("soreness") is not None and checkin["soreness"] <= 2:
        out["recover"].append("Add 10 minutes of easy mobility and light movement after practice.")
    if sev("academic_stress") >= 2:
        out["support"].append("Heavy academic week: tell your coach, and plan your study so it does not cut into sleep.")
    if sev("emotional_stress") >= 2 or (checkin.get("mood") or 5) <= 1:
        out["support"].append(f"Things sound heavy right now. Talk with your {at}, a coach you trust, or "
                              f"{prof['team'].get('counseling', 'the counseling center')}. You do not have to handle it alone.")
    if "extra_physical_load" in types:
        out["adjust"].append(f"Your note adds extra physical load ({types['extra_physical_load'].get('summary')}); it counts toward your training load today.")
    if "nutrition" in types:
        out["recover"].append("Eat a real meal before practice and a recovery snack right after it.")
    if "travel" in types:
        out["recover"] += list(life.get("travel_tips", []))

    sport.recommend_extra(status, md, ctx or {}, checkin, out)

    sp = prof.get("special_period")
    if special_active and sp and (player.get("class_year") or "").startswith(sp.get("class_prefix", "\0")):
        out["adjust"].append(sp.get("advice", ""))
    out["recover"].append("Eat a recovery snack and drink fluids right after practice.")
    kind = life.get("outside_load_kind")
    _, _, outside = weekly_loads(load_hist, today, kind)
    if outside > 0:
        out["recover"].append(f"{kind} has added {outside} load units this week; your coach can see this.")

    flag = (factors or {}).get("safety", "none")
    if flag == "crisis":
        out["support"].insert(0, "If you are thinking about harming yourself or are in crisis, call or text 988 now (Suicide and Crisis Lifeline), "
                                 f"or go to the nearest emergency department. Please also tell your {at}.")
    elif flag == "medical":
        out["support"].insert(0, f"Your note describes something the {at} needs to see today. Please contact them before training.")
    return status, out


def team_table(players, checks, loads, day, md, sport, outside_kind=None):
    """One row per active player for the coach dashboard."""
    active = players[players["status"] != "Inactive"]
    extra = sport.team_frame(active, day) if not active.empty else pd.DataFrame()
    rows = []
    for _, p in active.iterrows():
        pc = checks[checks["player_id"] == p["id"]] if not checks.empty else checks
        today_c = pc[pc["day"] == day] if not pc.empty else pc
        pl = loads[loads["player_id"] == p["id"]] if not loads.empty else loads
        this_wk, last_wk, outside = weekly_loads(pl, day, outside_kind)
        row = {
            "id": p["id"], "Player": p["name"], "Position": p["position"], "Class": p["class_year"], "Roster status": p["status"],
            "Status": "NO CHECK IN", "Wellness": None, "Sleep h": None, "Reasons": "", "Note": "",
            "Week load": this_wk, "Change %": (round(100 * (this_wk / last_wk - 1)) if last_wk else None),
            "Outside load": outside,
        }
        if not today_c.empty:
            c = today_c.iloc[-1]
            row["Status"] = c["status"]
            row["Wellness"] = int(sum(c[k] for k in WELLNESS_ITEMS))
            row["Sleep h"] = c["sleep_hours"]
            try:
                row["Reasons"] = "; ".join(r["reason"] for r in json.loads(c["reasons"] or "[]"))
            except Exception:
                row["Reasons"] = ""
            row["Note"] = c["note"] if isinstance(c["note"], str) else ""
        if not extra.empty and p["id"] in extra.index:
            row.update(extra.loc[p["id"]].to_dict())
        rows.append(row)
    df = pd.DataFrame(rows)
    if not df.empty:
        order = {"RED": 0, "AMBER": 1, "NO CHECK IN": 2, "GREEN": 3}
        df["_o"] = df["Status"].map(order)
        df = df.sort_values(["_o", "Player"]).drop(columns="_o")
    return df
