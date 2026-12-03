"""Volleyball: jump counts, sets played, arm swings, and the volleyball weekly template.

Jump counts are the main external load in volleyball. ARGOS accepts them three ways,
so staff can start with no equipment and add devices later:
  1. Estimated from position: practice minutes times the position's jumps per hour.
  2. Estimated from match stats: sets played times the position's jumps per set.
  3. Counted: from a wearable (such as VERT) or video, typed in or uploaded as a CSV.
A counted value replaces the estimate for the same day and session.
"""
import io
import json
from datetime import timedelta

import pandas as pd

from sports.common import md_label as _md_label, window_sum

NAME = "volleyball"
SPORT_WORD = "volleyball"
POSITIONS = ["Setter", "Outside Hitter", "Opposite", "Middle Blocker", "Libero", "Defensive Specialist"]
PAIN_AREAS = ["Knee (front)", "Knee (other)", "Shoulder", "Ankle", "Lower back", "Shin", "Foot", "Hip", "Hand or finger", "Other"]
PLAYER_SESSION_KINDS = ["Volleyball", "Match", "Lifting", "Conditioning", "Individual skill work"]
TEAM_SESSION_KINDS = ["Volleyball", "Lifting", "Conditioning"]  # match load comes from Match stats
PRACTICE_KIND = "Volleyball"
KIND_COLORS = {"Volleyball": "primary", "Match": "accent", "Lifting": "#8A96A3", "Conditioning": "highlight",
               "Individual skill work": "#5FA8D3", "Other training": "#5B6770"}
RECOVERY_DAYS = 1
DAY_OFF_LABELS = []

# Starting estimates. Edit them in Settings, and replace them with counted jumps when a device is available.
# Match jumps per set follow the ranges reported for setters (18 to 22), outside hitters (12 to 18), and
# middle blockers (18 to 23) in Lima, Palao, and Clemente (2019). Practice rates are conservative starting points.
DEFAULT_RATES = {
    "Setter": {"practice_per_hour": 55, "match_per_set": 20},
    "Outside Hitter": {"practice_per_hour": 45, "match_per_set": 15},
    "Opposite": {"practice_per_hour": 45, "match_per_set": 15},
    "Middle Blocker": {"practice_per_hour": 50, "match_per_set": 20},
    "Libero": {"practice_per_hour": 5, "match_per_set": 1},
    "Defensive Specialist": {"practice_per_hour": 5, "match_per_set": 1},
}
INTENSITY = {"Light (about 60% of normal jumping)": 0.6, "Normal": 1.0, "Heavy (about 130% of normal jumping)": 1.3}
JUMP_SPIKE = 1.30        # this week versus last week
JUMP_SPIKE_MIN = 250     # last week must have at least this many jumps before the spike rule applies
MATCH_MINUTES_PER_SET = 25

MD_FOCUS = {
    "MD": ("Match day", "Warm up with the team routine, compete, and eat a recovery snack within an hour of your last match."),
    "MD+1": ("Recovery day", "Usually the team's day off. If there is a session, it is light: mobility, ball control, and no heavy jumping."),
    "MD-4": ("Strength and power day", "Main lower body lift with landing and deceleration work, then skill work at moderate jump volume."),
    "MD-3": ("High volume day", "The longest and most demanding practice of the week: competitive drills and the week's highest jump count."),
    "MD-2": ("Speed and systems day", "Fast tempo offense and defense at moderate jump volume, plus shoulder care and an upper body lift."),
    "MD-1": ("Activation day", "Short and sharp: serve and pass, opponent scouting, and low jump volume. Often a travel day."),
    "TRAIN": ("Development training day", "No match within the next six days: follow the coach's development plan for today."),
    "NOEVENTS": ("Training day", "The match calendar is empty, so follow the coach's plan for today."),
}
AMBER_ADJUST = ["Cap your jumping today: shorten approach jumping and blocking reps, and keep the ball control work.",
                "Skip any extra conditioning; keep the skill and systems work."]
TEAM_COLUMNS = {"Jumps 7d": "{:.0f}", "Jumps change %": "{:+.0f}%", "Sets 7d": "{:.0f}", "Swings 7d": "{:.0f}"}
AI_SPORT_HINT = "players whose jump count rose sharply this week, and who played the most sets"


def md_label(today, match_days):
    return _md_label(today, match_days, RECOVERY_DAYS)


# ---------------- jump estimates ----------------
def rates():
    import db
    saved = db.get_json_setting("jump_rates", {}) or {}
    out = {}
    for pos, d in DEFAULT_RATES.items():
        s = saved.get(pos, {})
        out[pos] = {k: float(s.get(k, v)) for k, v in d.items()}
    return out


def practice_estimate(position, minutes, multiplier=1.0, r=None):
    r = r or rates()
    per_hour = r.get(position, {"practice_per_hour": 40})["practice_per_hour"]
    return int(round(per_hour * minutes / 60.0 * multiplier))


def match_estimate(position, sets, r=None):
    r = r or rates()
    return int(round(r.get(position, {"match_per_set": 12})["match_per_set"] * sets))


def daily_jumps(jc):
    """One row per player and day. A counted (device) value replaces the estimate for the same session label."""
    if jc is None or jc.empty:
        return pd.DataFrame(columns=["player_id", "day", "jumps"])
    g = jc.groupby(["player_id", "day", "label", "source"], as_index=False)["jumps"].sum()
    g["pri"] = (g["source"] == "device").astype(int)
    g = g.sort_values("pri").groupby(["player_id", "day", "label"], as_index=False).tail(1)
    return g.groupby(["player_id", "day"], as_index=False)["jumps"].sum()


# ---------------- per player context ----------------
def load_context(pid, day, match_counts=None):
    import db
    jc = db.jump_counts_df(since=day - timedelta(days=27), pid=pid)
    dj = daily_jumps(jc)
    ms = db.match_stats_df(since=day - timedelta(days=13), pid=pid)
    match_counts = match_counts or {}
    recent_match_days = [d for d in match_counts if day - timedelta(days=4) < d < day]
    recent_sets = window_sum(ms[ms["day"] < day] if not ms.empty else ms, "sets", day, 4, 0)
    return {
        "jumps_this_week": window_sum(dj, "jumps", day, 7, 0),
        "jumps_last_week": window_sum(dj, "jumps", day, 14, 7),
        "sets_this_week": window_sum(ms, "sets", day, 7, 0),
        "recent_match": bool(recent_match_days),
        "recent_sets": recent_sets,
        "matches_today": int(match_counts.get(day, 0)),
    }


def jump_spike(this_wk, last_wk):
    return last_wk >= JUMP_SPIKE_MIN and this_wk > JUMP_SPIKE * last_wk


def assess_extra(ctx, today):
    tw, lw = ctx.get("jumps_this_week", 0), ctx.get("jumps_last_week", 0)
    if jump_spike(tw, lw):
        return [("AMBER", f"Jumps this week up {100 * (tw / lw - 1):.0f}% on last week ({tw} versus {lw})")]
    return []


PAIN_ADVICE = {
    "Knee": "Knee: ask the athletic trainer before you jump today, and ask your coach to cap your approach jumps and blocking reps.",
    "Shoulder": "Shoulder: check with the athletic trainer before full arm swings and jump serves, and ask your coach to cap your swings today.",
    "Ankle": "Ankle: have the athletic trainer check it before net drills, and wear your brace or tape if they have prescribed it.",
    "Lower back": "Lower back: tell the athletic trainer and ask whether today's lift should change.",
}


def recommend_extra(status, md, ctx, checkin, out):
    if checkin.get("pain"):
        loc = (checkin.get("pain_location") or "").lower()
        for key, text in PAIN_ADVICE.items():
            if key.lower() in loc:
                out["adjust"].insert(0, text)
                if key == "Knee" and AMBER_ADJUST[0] in out["adjust"]:
                    out["adjust"].remove(AMBER_ADJUST[0])  # the knee advice already caps jumping
                break
    if ctx.get("matches_today", 0) >= 2:
        out["recover"].insert(0, "Two matches today: eat a carbohydrate snack and drink fluids between matches, and stay warm and moving between them.")
    if jump_spike(ctx.get("jumps_this_week", 0), ctx.get("jumps_last_week", 0)):
        out["adjust"].append("Your jump count this week is well above last week. Expect a capped jump volume today.")
    if status == "GREEN" and md in ("MD-4", "MD-3") and ctx.get("recent_match") and ctx.get("recent_sets", 0) <= 1:
        out["adjust"].append(f"You played {ctx.get('recent_sets', 0)} sets in the last matches, so expect a compensatory block today: "
                             "extra serve, pass, and approach reps and a short conditioning top up.")


# ---------------- coach dashboard ----------------
def team_frame(players, day):
    import db
    dj = daily_jumps(db.jump_counts_df(since=day - timedelta(days=13)))
    ms = db.match_stats_df(since=day - timedelta(days=6))
    rows = {}
    for pid in players["id"]:
        pj = dj[dj["player_id"] == pid] if not dj.empty else dj
        tw, lw = window_sum(pj, "jumps", day, 7, 0), window_sum(pj, "jumps", day, 14, 7)
        pm = ms[(ms["player_id"] == pid) & (ms["day"] <= day)] if not ms.empty else ms
        swings = int(pd.to_numeric(pm["attacks"], errors="coerce").fillna(0).sum() + pd.to_numeric(pm["serves"], errors="coerce").fillna(0).sum()) if not pm.empty else 0
        rows[pid] = {"Jumps 7d": tw, "Jumps change %": (round(100 * (tw / lw - 1)) if lw else None),
                     "Sets 7d": int(pm["sets"].sum()) if not pm.empty else 0, "Swings 7d": swings,
                     "_jump_spike": jump_spike(tw, lw)}
    return pd.DataFrame.from_dict(rows, orient="index")


def tiles(df, colors):
    n = int(df["_jump_spike"].fillna(False).astype(bool).sum()) if "_jump_spike" in df else 0
    return [(n, "Jump count spike", colors["highlight"])]


def brief_line(r):
    chg = r.get("Jumps change %")
    chg = "" if chg is None or pd.isna(chg) else f" ({chg:+.0f}% on last week)"
    return f"jumps last 7 days {r.get('Jumps 7d')}{chg}, sets last 7 days {r.get('Sets 7d')}, swings {r.get('Swings 7d')}"


def rules_text():
    return (f"- Amber when her jumps in the last 7 days are more than {int((JUMP_SPIKE - 1) * 100)}% above the 7 days before "
            f"(once last week had at least {JUMP_SPIKE_MIN} jumps).\n"
            "- Jump counts use counted values (wearable or video) when you enter them. Otherwise ARGOS estimates them: practice "
            "minutes times her position's jumps per hour, and sets played times her position's jumps per set (edit the rates below).")


def team_session_fields(st):
    c1, c2 = st.columns(2)
    intensity = c1.selectbox("Jump volume in this practice", list(INTENSITY), index=1, key="ts_int")
    second = c2.checkbox("Second practice today", key="ts_second")
    return {"multiplier": INTENSITY[intensity], "label": "Practice 2" if second else "Practice"}


def team_session_hook(active, day, kind, minutes, extra):
    """After a team practice is saved, write each player's estimated jumps."""
    if kind != PRACTICE_KIND:
        return None
    import db
    r = rates()
    for _, p in active.iterrows():
        db.set_jump_count(int(p["id"]), day, "estimate", extra.get("label", "Practice"),
                          practice_estimate(p["position"], minutes, extra.get("multiplier", 1.0), r))
    return "Estimated jumps saved for each player from her position."


# ---------------- coach data entry ----------------
ALIASES = {
    "player": ["player", "name", "athlete", "player name"],
    "sets": ["sets", "sp", "sets played", "s"],
    "attacks": ["attacks", "ta", "attack attempts", "total attacks", "att"],
    "serves": ["serves", "total serves", "serve attempts", "tsa", "serve"],
    "jumps": ["jumps", "jump count", "total jumps", "jump", "count"],
}


def _match_columns(df):
    cols = {c.strip().lower(): c for c in df.columns}
    out = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in cols:
                out[key] = cols[n]
                break
    return out


def _match_names(names, active):
    """Map names from a file to roster ids: exact (case insensitive), then unique last name."""
    roster = {n.lower().strip(): int(i) for i, n in zip(active["id"], active["name"])}
    last = {}
    for i, n in zip(active["id"], active["name"]):
        last.setdefault(n.split()[-1].lower(), []).append(int(i))
    out = []
    for n in names:
        key = str(n).lower().strip()
        if "," in key:  # "Reyes, Camila"
            a, b = [x.strip() for x in key.split(",", 1)]
            key = f"{b} {a}"
        if key in roster:
            out.append(roster[key])
        elif key.split() and len(last.get(key.split()[-1], [])) == 1:
            out.append(last[key.split()[-1]][0])
        else:
            out.append(None)
    return out


def parse_upload(data, active, needed):
    """Read a CSV of per player numbers. Returns (DataFrame with id and the needed columns, unmatched names)."""
    df = pd.read_csv(io.BytesIO(data)) if isinstance(data, (bytes, bytearray)) else pd.read_csv(data)
    cols = _match_columns(df)
    if "player" not in cols or any(k not in cols for k in needed):
        missing = [k for k in ["player"] + needed if k not in cols]
        raise ValueError("The file needs columns named " + ", ".join(k.capitalize() for k in missing) + ".")
    ids = _match_names(df[cols["player"]].tolist(), active)
    out = pd.DataFrame({"id": ids, "name_in_file": df[cols["player"]]})
    for k in needed + [k for k in ("attacks", "serves") if k in cols and k not in needed]:
        out[k] = pd.to_numeric(df[cols[k]], errors="coerce")
    unmatched = out[out["id"].isna()]["name_in_file"].astype(str).tolist()
    return out[out["id"].notna()].astype({"id": int}), unmatched


def save_match_stats(day, rows, active, log_load=True, minutes_per_set=MATCH_MINUTES_PER_SET, rpe=7):
    """rows: iterable of dicts with id, sets, attacks, serves. Writes stats, jump estimates, and match loads."""
    import db
    r = rates()
    pos = dict(zip(active["id"], active["position"]))
    n = 0
    for row in rows:
        pid = int(row["id"])
        sets = row.get("sets")
        sets = None if sets is None or pd.isna(sets) else int(sets)
        att = row.get("attacks"); srv = row.get("serves")
        att = None if att is None or pd.isna(att) else int(att)
        srv = None if srv is None or pd.isna(srv) else int(srv)
        db.upsert_match_stats(pid, day, sets, att, srv)
        db.set_jump_count(pid, day, "estimate", "Match", match_estimate(pos.get(pid, ""), sets, r) if sets else None)
        if log_load:
            db.delete_loads_like(pid, day, "Match (from stats)%")
            if sets:
                db.add_load(pid, day, "Match", "Match (from stats)", sets * minutes_per_set, rpe)
        n += 1
    return n


def entry_ui(day, active, match_days):
    import streamlit as st
    import db
    st.markdown("#### Match stats")
    st.caption("Enter sets played for each player after every match (from the box score, VolleyMetrics, or Volleystation). "
               "ARGOS turns sets into estimated jumps and, if you tick the box, into match load. Attack attempts and serves "
               "add up to arm swings for shoulder load. On a day with two matches, enter the totals for the day.")
    past = sorted([d for d in set(match_days) if d <= day], reverse=True)
    if not past:
        st.caption("Add matches in the Calendar tab first.")
    else:
        mday = st.selectbox("Match day", past, format_func=lambda d: d.strftime("%a %b %d"), key="vb_mday")
        ms = db.match_stats_df(since=mday)
        ms = ms[ms["day"] == mday].set_index("player_id") if not ms.empty else pd.DataFrame()

        def cur(pid, col):
            if ms.empty or pid not in ms.index:
                return None
            v = ms.loc[pid, col]
            return None if pd.isna(v) else int(v)
        grid = pd.DataFrame({"id": active["id"], "Player": active["name"], "Position": active["position"],
                             "Sets": [cur(i, "sets") for i in active["id"]],
                             "Attack attempts": [cur(i, "attacks") for i in active["id"]],
                             "Serves": [cur(i, "serves") for i in active["id"]]})
        ed = st.data_editor(grid, hide_index=True, disabled=["id", "Player", "Position"], key=f"vb_ms_{mday}",
                            column_config={"id": None,
                                           "Sets": st.column_config.NumberColumn(min_value=0, max_value=15, step=1),
                                           "Attack attempts": st.column_config.NumberColumn(min_value=0, max_value=200, step=1),
                                           "Serves": st.column_config.NumberColumn(min_value=0, max_value=100, step=1)})
        c1, c2, c3 = st.columns([2, 1, 1])
        log_load = c1.checkbox("Also log match load for everyone who played", value=True, key="vb_logload")
        mps = c2.number_input("Minutes per set", 10, 45, MATCH_MINUTES_PER_SET, key="vb_mps")
        rpe = c3.slider("Typical match rating", 0, 10, 7, key="vb_rpe")
        if st.button("Save match stats", key="vb_ms_save"):
            rows = [{"id": r["id"], "sets": r["Sets"], "attacks": r["Attack attempts"], "serves": r["Serves"]} for _, r in ed.iterrows()]
            save_match_stats(mday, rows, active, log_load, int(mps), int(rpe))
            st.success("Match stats saved. Estimated jumps and match loads are updated.")
        with st.expander("Import match stats from a file (CSV)"):
            st.caption("Export the box score to Excel, keep one row per player, and name the columns Player, Sets, Attacks, and Serves. "
                       "Save as CSV and upload it here. Names must match the roster (first and last, or a unique last name).")
            up = st.file_uploader("Stats file", type=["csv"], key=f"vb_ms_up_{mday}")
            if up is not None:
                try:
                    parsed, unmatched = parse_upload(up.getvalue(), active, ["sets"])
                    st.dataframe(parsed.merge(active[["id", "name"]], on="id")[["name", "sets"] + [c for c in ("attacks", "serves") if c in parsed]],
                                 hide_index=True)
                    if unmatched:
                        st.warning("Not matched to the roster (check spelling): " + ", ".join(unmatched))
                    if st.button("Save these stats", key="vb_ms_up_save"):
                        save_match_stats(mday, parsed.to_dict("records"), active, log_load, int(mps), int(rpe))
                        st.success(f"Saved stats for {len(parsed)} players.")
                except Exception as e:
                    st.error(f"That file could not be read: {e}")

    st.markdown("#### Counted jumps (wearables or video)")
    st.caption("If you have jump counts from a device such as VERT, or counted from video, enter them here. "
               "A counted value replaces the estimate for that day and session. Leave a cell blank to go back to the estimate.")
    c1, c2 = st.columns(2)
    jday = c1.date_input("Date", value=day, key="vb_jday")
    label = c2.selectbox("Session", ["Practice", "Practice 2", "Match"], key="vb_jlabel")
    jc = db.jump_counts_df(since=jday)
    have = jc[(jc["day"] == jday) & (jc["source"] == "device") & (jc["label"] == label)].set_index("player_id")["jumps"] if not jc.empty else pd.Series(dtype=int)
    grid = pd.DataFrame({"id": active["id"], "Player": active["name"],
                         "Counted jumps": [int(have[i]) if i in have.index else None for i in active["id"]]})
    jed = st.data_editor(grid, hide_index=True, disabled=["id", "Player"], key=f"vb_jc_{jday}_{label}",
                         column_config={"id": None, "Counted jumps": st.column_config.NumberColumn(min_value=0, max_value=1500, step=1)})
    if st.button("Save counted jumps", key="vb_jc_save"):
        for _, r in jed.iterrows():
            v = r["Counted jumps"]
            db.set_jump_count(int(r["id"]), jday, "device", label, int(v) if pd.notna(v) else None)
        st.success("Counted jumps saved.")
    with st.expander("Upload counted jumps from a file (CSV)"):
        st.caption("One row per player with columns Player and Jumps (most device exports can be trimmed to these two columns).")
        up = st.file_uploader("Jump file", type=["csv"], key=f"vb_jc_up_{jday}_{label}")
        if up is not None:
            try:
                parsed, unmatched = parse_upload(up.getvalue(), active, ["jumps"])
                st.dataframe(parsed.merge(active[["id", "name"]], on="id")[["name", "jumps"]], hide_index=True)
                if unmatched:
                    st.warning("Not matched to the roster (check spelling): " + ", ".join(unmatched))
                if st.button("Save these jump counts", key="vb_jc_up_save"):
                    for _, r in parsed.iterrows():
                        if pd.notna(r["jumps"]):
                            db.set_jump_count(int(r["id"]), jday, "device", label, int(r["jumps"]))
                    st.success(f"Saved counted jumps for {len(parsed)} players.")
            except Exception as e:
                st.error(f"That file could not be read: {e}")


def settings_ui():
    import streamlit as st
    import db
    st.markdown("#### Jump estimate rates")
    st.caption("Starting estimates by position. Replace them with your own averages once you have counted jumps for a few weeks.")
    r = rates()
    grid = pd.DataFrame([{"Position": p, "Practice jumps per hour": v["practice_per_hour"], "Match jumps per set": v["match_per_set"]}
                         for p, v in r.items()])
    ed = st.data_editor(grid, hide_index=True, disabled=["Position"], key="vb_rates",
                        column_config={"Practice jumps per hour": st.column_config.NumberColumn(min_value=0, max_value=200, step=1),
                                       "Match jumps per set": st.column_config.NumberColumn(min_value=0, max_value=60, step=1)})
    if st.button("Save jump rates", key="vb_rates_save"):
        new = {row["Position"]: {"practice_per_hour": float(row["Practice jumps per hour"] or 0),
                                 "match_per_set": float(row["Match jumps per set"] or 0)} for _, row in ed.iterrows()}
        db.set_setting("jump_rates", json.dumps(new))
        st.success("Jump rates saved. New sessions use them; earlier estimates stay as they were.")


def player_trends(player, day, color):
    import streamlit as st
    import db
    dj = daily_jumps(db.jump_counts_df(since=day - timedelta(days=27), pid=player["id"]))
    if dj.empty:
        return
    dj["week"] = dj["day"].apply(lambda d: d - timedelta(days=d.weekday()))
    wk = dj.groupby("week")["jumps"].sum().rename("Jumps")
    st.markdown("**Jumps per week (estimated or counted)**")
    st.bar_chart(wk, height=200, color=color)


# ---------------- demo ----------------
def demo_schedule(rnd, today, days, opponents):
    """Friday and Saturday conference matches, plus one tournament weekend with two matches on Friday."""
    out = []
    d = today - timedelta(days=days)
    k = 0
    while d <= today + timedelta(days=8):
        if d.weekday() in (4, 5):
            out.append((d, opponents[k % len(opponents)])); k += 1
            if d.weekday() == 4 and today - timedelta(days=days) <= d < today - timedelta(days=days - 7):
                out.append((d, opponents[k % len(opponents)] + " (tournament)")); k += 1
        d += timedelta(days=1)
    return out


def demo_history(rnd, pid, position, starter, day, match_counts, rows, add_load, spike=False, today=None):
    r = DEFAULT_RATES
    if day in match_counts:
        sets = 0
        for _ in range(match_counts[day]):
            n = rnd.choice([3, 3, 4, 4, 5])
            sets += n if (starter or position == "Libero") else rnd.choice([0, 0, 1, 2])
        att = {"Outside Hitter": (8, 12), "Opposite": (7, 11), "Middle Blocker": (4, 7), "Setter": (1, 2)}.get(position, (0, 0))
        attacks = sum(rnd.randint(*att) for _ in range(sets)) if sets else 0
        serves = sum(rnd.randint(2, 5) for _ in range(sets)) if sets and position != "Libero" else 0
        rows["match_stats"].append(dict(player_id=pid, day=day, sets=sets, attacks=attacks, serves=serves))
        if sets:
            rows["jump_counts"].append(dict(player_id=pid, day=day, source="estimate", label="Match",
                                            jumps=int(round(r[position]["match_per_set"] * sets * rnd.uniform(0.85, 1.15)))))
            add_load("Match", "Match (from stats)", sets * MATCH_MINUTES_PER_SET, rnd.randint(6, 9))
        return
    wd = day.weekday()
    plan = {0: (120, 1.0), 1: (135, 1.3), 2: (110, 1.0), 3: (75, 0.6)}.get(wd)
    if plan:
        mins, mult = plan
        add_load("Volleyball", "Team practice", mins, rnd.randint(4, 7) if mult < 1.2 else rnd.randint(6, 8))
        rows["jump_counts"].append(dict(player_id=pid, day=day, source="estimate", label="Practice",
                                        jumps=int(round(r[position]["practice_per_hour"] * mins / 60 * mult * rnd.uniform(0.9, 1.1)))))
        if wd in (0, 2):
            add_load("Lifting", "Team lift", 45, rnd.randint(5, 7))
    if spike and today is not None and today - timedelta(days=6) <= day < today and wd in (0, 1, 2, 3):
        add_load("Individual skill work", "Extra attacking reps", 45, 6)
        rows["jump_counts"].append(dict(player_id=pid, day=day, source="estimate", label="Extra reps", jumps=70))
