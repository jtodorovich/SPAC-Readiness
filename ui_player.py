"""Player screens: daily check in, today's plan, session log, and trends."""
import json
from datetime import timedelta

import streamlit as st

import db
import engine
import services
import team_profile
import theme

SCALES = {
    "fatigue": ("How fresh do you feel?", ["1 Always tired", "2 More tired than normal", "3 Normal", "4 Fresh", "5 Very fresh"]),
    "sleep_quality": ("How well did you sleep?", ["1 Very poorly", "2 Poorly", "3 Normal", "4 Well", "5 Very restful"]),
    "soreness": ("How do your muscles feel?", ["1 Very sore", "2 Sore", "3 Normal", "4 Good", "5 Feeling great"]),
    "stress": ("How is your stress level?", ["1 Very stressed", "2 Stressed", "3 Normal", "4 Relaxed", "5 Very relaxed"]),
    "mood": ("How is your mood?", ["1 Very low or irritable", "2 Low", "3 Normal", "4 Good", "5 Very positive"]),
}
RPE = ["0 Rest", "1 Very, very easy", "2 Easy", "3 Moderate", "4 Somewhat hard", "5 Hard", "6", "7 Very hard", "8", "9", "10 Maximal"]


def session_kinds():
    sport = team_profile.sport()
    out = list(sport.PLAYER_SESSION_KINDS)
    ok = team_profile.get("life.outside_load_kind")
    if ok and ok not in out:
        out.append(ok)
    return out + ["Other training"]


def kind_palette():
    sport = team_profile.sport()
    pal = {k: theme.color_for(v) for k, v in sport.KIND_COLORS.items()}
    ok = team_profile.get("life.outside_load_kind")
    if ok:
        pal[ok] = "#C69214"
    return pal


def render(player):
    day = services.today()
    md, _ = services.md_for(day)
    first = player["name"].split()[0]
    app = team_profile.get("app.name")
    theme.hero(f"{app}  |  PLAYER", f"Hi, {first}", f"{day:%A, %B} {day.day}  |  {engine.pretty_md(md)}", byline=False)
    if services.pilot_mode():
        theme.pilot_banner()
    existing = db.checkins_df(player["id"], day)
    existing = existing[existing["day"] == day]
    tabs = st.tabs(["Today", "Check in", "Log a session", "My trends", "About my data"])
    with tabs[0]:
        if existing.empty:
            st.info("You have not checked in today. Open the **Check in** tab; it takes about a minute.")
        else:
            show_plan(existing.iloc[-1])
    with tabs[1]:
        checkin_form(player, day, existing)
    with tabs[2]:
        session_log(player, day)
    with tabs[3]:
        trends(player, day)
    with tabs[4]:
        privacy()
    st.divider()
    if st.button("Sign out", key="p_signout"):
        for k in ("role", "player_id"):
            st.session_state.pop(k, None)
        st.rerun()


def show_plan(row):
    try:
        plan = json.loads(row["message"] or "{}")
    except Exception:
        plan = {}
    out = plan.get("out", {})
    theme.status_box(row["status"], out.get("headline", ""))
    if plan.get("message"):
        st.markdown(f"> {plan['message']}")
    theme.card("Support first", out.get("support"))
    theme.card("Today's session", [out.get("today", "")])
    theme.card("Your adjustments", out.get("adjust"))
    theme.card("Recovery to do today", out.get("recover"))
    facs = plan.get("factors", {}).get("factors", [])
    if facs:
        with st.expander(f"How {team_profile.get('app.name')} read your note"):
            for f in facs:
                st.write(f"**{f['type'].replace('_', ' ').capitalize()}** (level {f['severity']} of 3): {f['summary']}")
    st.caption("Recommendations support your coaches and athletic trainer; they do not replace them. If anything feels wrong, tell the athletic trainer.")


def checkin_form(player, day, existing):
    sport = team_profile.sport()
    prev = existing.iloc[-1].to_dict() if not existing.empty else {}
    prev = {k: (None if (isinstance(v, float) and v != v) else v) for k, v in prev.items()}  # NaN to None
    if prev:
        st.success("You already checked in today. Submitting again replaces it.")
    with st.form("checkin"):
        vals = {}
        for key, (q, opts) in SCALES.items():
            default = opts[int(prev[key]) - 1] if prev.get(key) else opts[2]
            pick = st.select_slider(q, options=opts, value=default, key=f"ci_{key}")
            vals[key] = int(pick.split()[0])
        vals["sleep_hours"] = st.number_input("Hours of sleep last night", min_value=0.0, max_value=14.0, step=0.5,
                                              value=float(prev.get("sleep_hours") or 7.0))
        vals["pain"] = st.toggle("I have pain or an injury", value=bool(prev.get("pain")))
        c1, c2 = st.columns(2)
        if sport.PAIN_AREAS:
            opts = [""] + sport.PAIN_AREAS
            cur = prev.get("pain_location") or ""
            vals["pain_location"] = c1.selectbox("Where?", opts, index=opts.index(cur) if cur in opts else 0,
                                                 format_func=lambda x: x or "Choose an area")
        else:
            vals["pain_location"] = c1.text_input("Where?", value=prev.get("pain_location") or "", placeholder="Left shin")
        vals["pain_level"] = c2.slider("Pain level (0 none, 10 worst)", 0, 10, int(prev.get("pain_level") or 0))
        vals["ill"] = st.checkbox("I feel sick (fever, vomiting, flu like symptoms)", value=bool(prev.get("ill")))
        vals["note"] = st.text_area("Anything else today?", value=prev.get("note") or "", max_chars=1200,
                                    placeholder=team_profile.get("life.note_placeholder", ""))
        go = st.form_submit_button("Submit check in", width="stretch")
    if go:
        if not vals["pain"]:
            vals["pain_location"], vals["pain_level"] = "", None
        with st.spinner("Building your plan for today..."):
            services.process_checkin(player, day, vals)
        st.success("Check in saved. Your plan is on the Today tab.")
        st.rerun()


def session_log(player, day):
    ok = team_profile.get("life.outside_load_kind", "Outside activity")
    st.write(f"Rate each session about 30 minutes after it ends. Count activity outside team sessions too ({ok.lower()}).")
    with st.form("load"):
        c1, c2 = st.columns(2)
        when = c1.date_input("Date", value=day, max_value=day, min_value=day - timedelta(days=6))
        kind = c2.selectbox("Type", session_kinds())
        activity = st.text_input("What was it?", placeholder=team_profile.get("life.session_placeholder", ""))
        c3, c4 = st.columns(2)
        minutes = c3.number_input("Minutes", min_value=5, max_value=300, value=60, step=5)
        rpe = c4.select_slider("How hard was the whole session?", options=RPE, value=RPE[5])
        go = st.form_submit_button("Save session", width="stretch")
    if go:
        db.add_load(player["id"], when, kind, activity or kind, int(minutes), int(rpe.split()[0]))
        st.success(f"Saved: {int(minutes)} minutes at {rpe.split()[0]} gives {int(minutes) * int(rpe.split()[0])} load units.")
    recent = db.loads_df(player["id"], day - timedelta(days=6))
    if not recent.empty:
        st.markdown("**This week**")
        for _, r in recent.sort_values("day", ascending=False).iterrows():
            c1, c2 = st.columns([5, 1])
            c1.write(f"{r['day'].strftime('%a %b %d')}  |  {r['kind']}: {r['activity']}  |  {r['minutes']} min at {r['rpe']} = **{r['load']}**")
            if c2.button("Remove", key=f"rm_{r['id']}"):
                db.delete_load(int(r["id"]), player["id"])
                st.rerun()


def trends(player, day):
    c = theme.colors()
    hist = db.checkins_df(player["id"], day - timedelta(days=27))
    if hist.empty:
        st.info("Your trends appear after a few check ins.")
        return
    hist["Wellness (of 25)"] = hist[engine.WELLNESS_ITEMS].sum(axis=1)
    st.markdown("**Wellness, last 4 weeks**")
    st.line_chart(hist.set_index("day")[["Wellness (of 25)"]], height=220, color=c["accent"])
    st.markdown("**Sleep hours**")
    st.bar_chart(hist.set_index("day")[["sleep_hours"]].rename(columns={"sleep_hours": "Hours"}), height=200, color=c["primary"])
    loads = db.loads_df(player["id"], day - timedelta(days=27))
    if not loads.empty:
        loads["week"] = loads["day"].apply(lambda d: d - timedelta(days=d.weekday()))
        wk = loads.pivot_table(index="week", columns="kind", values="load", aggfunc="sum").fillna(0)
        st.markdown("**Weekly load by type (minutes times rating)**")
        pal = kind_palette()
        ks = [k for k in pal if k in wk.columns]
        if ks:
            st.bar_chart(wk[ks], height=220, color=[pal[k] for k in ks])
    team_profile.sport().player_trends(player, day, c["highlight"])


def privacy():
    app = team_profile.get("app.name")
    st.markdown(f"""
**What {app} collects:** your daily check in answers, your session ratings, and any note you write.

**Who sees it:** you and the staff your program authorizes: coaches, strength and conditioning staff, and athletic trainers. Other players cannot see your data.

**How notes are handled:** your note is read by an AI model (Anthropic's Claude) to turn it into training adjustments. Do not put anyone else's name or private medical details in a note; tell the athletic trainer directly instead.

**What {app} does not do:** it does not diagnose anything, and it never replaces the athletic trainer or team physician. Medical and return to play decisions belong to sports medicine.
""")
