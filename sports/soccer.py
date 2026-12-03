"""Soccer: match minutes, top speed exposures, and the soccer weekly template."""
from datetime import timedelta

import pandas as pd

from sports.common import md_label as _md_label

NAME = "soccer"
SPORT_WORD = "soccer"
POSITIONS = ["Goalkeeper", "Defender", "Midfielder", "Forward"]
PAIN_AREAS = []  # free text location for soccer
PLAYER_SESSION_KINDS = ["Soccer", "Match", "Lifting"]
TEAM_SESSION_KINDS = ["Soccer", "Match", "Lifting"]
PRACTICE_KIND = "Soccer"
KIND_COLORS = {"Soccer": "primary", "Match": "accent", "Lifting": "#8A96A3", "Other training": "#5B6770"}
RECOVERY_DAYS = 2
DAY_OFF_LABELS = ["MD+2"]
SPEED_DUE_DAYS = 7

MD_FOCUS = {
    "MD": ("Match day", "Warm up with your program, compete, and eat a recovery snack right after the match."),
    "MD+1": ("Recovery day", "Starters recover with mobility and light work. Players who played less than 45 minutes do a compensatory session."),
    "MD+2": ("Day off from soccer", "Use it for sleep, study, and food."),
    "MD-4": ("Strength and acceleration day", "Small sided games in tight spaces and the main lower body lift, including Nordic hamstring work."),
    "MD-3": ("Endurance and top speed day", "The hardest field day of the week: large sided games and 3 to 6 runs above 90% of your top speed."),
    "MD-2": ("Speed and tactical day", "Medium sided games, set pieces, and short sharp sprints at lower volume."),
    "MD-1": ("Activation day", "Short and sharp: rondos, set pieces, and a few quick accelerations. Rest up."),
    "TRAIN": ("Development training day", "No match within the next six days: follow the coach's development plan for today."),
    "NOEVENTS": ("Training day", "The match calendar is empty, so follow the coach's plan for today."),
}
AMBER_ADJUST = ["Lower your high speed running and contact volume today.",
                "Skip any extra conditioning top up; keep the technical and tactical work."]
TEAM_COLUMNS = {"Days since top speed": "{:.0f}", "Last match min": "{:.0f}"}
AI_SPORT_HINT = "players due for top speed work"


def md_label(today, match_days):
    return _md_label(today, match_days, RECOVERY_DAYS)


# ---------------- per player context ----------------
def load_context(pid, day, match_counts=None):
    import db
    m = db.minutes_df()
    m = m[(m["player_id"] == pid) & (m["day"] < day)] if not m.empty else m
    last_min = int(m.sort_values("day").iloc[-1]["minutes"]) if not m.empty else None
    s = db.speed_df()
    s = s[(s["player_id"] == pid) & (s["day"] <= day)] if not s.empty else s
    days_speed = (day - s["day"].max()).days if not s.empty else None
    return {"last_match_minutes": last_min, "days_since_speed": days_speed}


def assess_extra(ctx, today):
    return []


def recommend_extra(status, md, ctx, checkin, out):
    lm = ctx.get("last_match_minutes")
    if md == "MD+1" and lm is not None and lm < 45 and status == "GREEN":
        out["adjust"].append(f"You played {lm} minutes last match, so today is a compensatory session: match style small sided games and 2 to 4 sprints.")
    ds = ctx.get("days_since_speed")
    if status == "GREEN" and md not in ("MD", "MD-1", "MD+1", "MD+2", "DAYOFF"):
        if ds is None or ds >= SPEED_DUE_DAYS:
            out["adjust"].append("You are due for top speed work: ask for 2 to 4 short sprints above 90% of your top speed today.")


# ---------------- coach dashboard ----------------
def team_frame(players, day):
    import db
    mins = db.minutes_df(); sp = db.speed_df()
    rows = {}
    for pid in players["id"]:
        s = sp[(sp["player_id"] == pid) & (sp["day"] <= day)] if not sp.empty else sp
        last = s["day"].max() if not s.empty else None
        m = mins[(mins["player_id"] == pid) & (mins["day"] <= day)] if not mins.empty else mins
        rows[pid] = {"Days since top speed": (day - last).days if last else None,
                     "Last match min": int(m.sort_values("day").iloc[-1]["minutes"]) if not m.empty else None}
    return pd.DataFrame.from_dict(rows, orient="index")


def tiles(df, colors):
    due = int((df["Days since top speed"].isna() | (df["Days since top speed"] >= SPEED_DUE_DAYS)).sum())
    return [(due, "Due for top speed", colors["highlight"])]


def brief_line(r):
    return f"days since top speed {r.get('Days since top speed')}, last match minutes {r.get('Last match min')}"


def rules_text():
    return f"- A player is due for top speed work after {SPEED_DUE_DAYS} days without a run above 90% of her top speed."


def team_session_fields(st):
    return {}


def team_session_hook(active, day, kind, minutes, extra):
    return None


def settings_ui():
    return None


# ---------------- coach data entry ----------------
def entry_ui(day, active, match_days):
    import streamlit as st
    import db
    st.markdown("#### Match minutes")
    past = sorted([d for d in set(match_days) if d <= day], reverse=True)
    if not past:
        st.caption("Add matches in the Calendar tab first.")
    else:
        mday = st.selectbox("Match", past, format_func=lambda d: d.strftime("%a %b %d"), key="mm_day")
        m = db.minutes_df()
        cur = m[m["day"] == mday].set_index("player_id")["minutes"] if not m.empty else pd.Series(dtype=int)
        grid = pd.DataFrame({"id": active["id"], "Player": active["name"], "Minutes": [int(cur.get(i, 0)) for i in active["id"]]})
        ed = st.data_editor(grid, hide_index=True, disabled=["id", "Player"], key=f"mm_ed_{mday}",
                            column_config={"id": None, "Minutes": st.column_config.NumberColumn(min_value=0, max_value=130, step=1)})
        if st.button("Save match minutes", key="mm_save"):
            for _, r in ed.iterrows():
                db.upsert_minutes(int(r["id"]), mday, int(r["Minutes"]) if pd.notna(r["Minutes"]) and r["Minutes"] else None)
            st.success("Match minutes saved.")

    st.markdown("#### Top speed exposures")
    st.caption("Tick each player who ran above 90% of her top speed in this session (from GPS, timing gates, or the coach's eye).")
    sday = st.date_input("Session date", value=day, key="sp_day")
    s = db.speed_df()
    have = set(s[s["day"] == sday]["player_id"]) if not s.empty else set()
    picked = st.multiselect("Reached top speed", active["name"].tolist(),
                            default=[n for i, n in zip(active["id"], active["name"]) if i in have], key=f"sp_pick_{sday}")
    if st.button("Save top speed exposures", key="sp_save"):
        for i, n in zip(active["id"], active["name"]):
            db.set_speed(int(i), sday, n in picked)
        st.success("Saved.")


def player_trends(player, day, color):
    return None


# ---------------- demo ----------------
def demo_schedule(rnd, today, days, opponents):
    out = []
    d = today - timedelta(days=days)
    while d <= today + timedelta(days=7):
        if d.weekday() == 6:
            out.append((d, rnd.choice(opponents)))
        d += timedelta(days=1)
    out.append((today - timedelta(days=10), "vs Radford (midweek)"))
    return out


def demo_history(rnd, pid, position, starter, day, match_counts, rows, add_load, spike=False, today=None):
    if day in match_counts:
        mins = rnd.randint(70, 90) if starter else rnd.choice([0, 0, 10, 20, 35, 60])
        rows["minutes_played"].append(dict(player_id=pid, day=day, minutes=mins))
        if mins:
            add_load("Match", "Match", mins, rnd.randint(7, 9))
    elif day.weekday() != 1:
        add_load("Soccer", "Team practice", rnd.choice([75, 90, 100]), rnd.randint(4, 7))
        if day.weekday() in (2, 4):
            add_load("Lifting", "Team lift", 40, rnd.randint(5, 7))
        if day.weekday() == 3 and rnd.random() < 0.6:
            rows["speed_exposures"].append(dict(player_id=pid, day=day))
