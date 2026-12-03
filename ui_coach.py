"""Coach screens: team dashboard, loads, data entry, roster and codes, calendar, settings."""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import ai
import db
import engine
import services
import team_profile
import theme
import ui_player

ROSTER_STATUS = ["Active", "Injured", "Inactive"]
BASE_EVENT_KINDS = ["Match", "Travel", "Exams", "Day off", "Other"]
PHASES = ["In season", "Nonchampionship segment (spring)", "Out of season", "Summer or break"]
DEFAULT_PIN = "coach2026"


def render():
    day = services.today()
    app = team_profile.get("app.name")
    theme.hero(f"{app}  |  COACH", "Team readiness", f"{day:%A, %B} {day.day}, {day.year}")
    if services.pilot_mode():
        theme.pilot_banner()
    if str(services.secret("COACH_PIN", DEFAULT_PIN)) == DEFAULT_PIN:
        st.warning("The staff PIN is still the default. Set COACH_PIN in the app secrets before sharing the link.")
    tabs = st.tabs(["Today", "Player detail", "Loads", "Enter data", "Roster and codes", "Calendar", "Settings"])
    with tabs[0]:
        today_tab(day)
    with tabs[1]:
        detail_tab(day)
    with tabs[2]:
        loads_tab(day)
    with tabs[3]:
        entry_tab(day)
    with tabs[4]:
        roster_tab()
    with tabs[5]:
        calendar_tab(day)
    with tabs[6]:
        settings_tab()
    st.divider()
    if st.button("Sign out", key="c_signout"):
        st.session_state.pop("role", None)
        st.rerun()


def _team(day):
    sport = team_profile.sport()
    players = db.players_df()
    checks = db.checkins_df(since=day - timedelta(days=35))
    loads = db.loads_df(since=day - timedelta(days=21))
    md, _ = services.md_for(day, sport)
    df = engine.team_table(players, checks, loads, day, md, sport, team_profile.get("life.outside_load_kind"))
    return df, md


def today_tab(day):
    sport = team_profile.sport()
    c = theme.colors()
    df, md = _team(day)
    if df.empty:
        st.info("No players yet. Add your roster in **Roster and codes**, or load demo data in **Settings**.")
        return
    focus = engine.DAYOFF_FOCUS[0] if md == "DAYOFF" else engine.focus_for(sport.MD_FOCUS, md)[0]
    chips = theme.chip(engine.pretty_md(md), bg="#E7EBF1", fg=c["primary"]) + theme.chip(focus, bg="#FBF3E0", fg="#6B4E00")
    n_today = services.match_counts().get(day, 0)
    if n_today >= 2:
        chips += theme.chip(f"{n_today} matches today", bg="#F8E8EA", fg="#A6192E")
    st.markdown(chips, unsafe_allow_html=True)
    counts = df["Status"].value_counts()
    theme.tiles_row([
        (f"{int((df['Status'] != 'NO CHECK IN').sum())}/{len(df)}", "Checked in", c["primary"]),
        (int(counts.get("RED", 0)), "See trainer first", theme.STATUS_COLORS["RED"][1]),
        (int(counts.get("AMBER", 0)), "Modify today", theme.STATUS_COLORS["AMBER"][1]),
        (int(counts.get("GREEN", 0)), "Train as planned", theme.STATUS_COLORS["GREEN"][1]),
    ] + sport.tiles(df, c))
    flagged = df[df["Status"].isin(["RED", "AMBER"])]
    if not flagged.empty:
        st.markdown("#### Needs attention before training")
        for _, r in flagged.iterrows():
            theme.attention_card(r["Status"], r["Player"], f"{r['Position']}, {r['Class']}", r["Reasons"], r["Note"])

    st.markdown("#### Full team")
    ok = team_profile.get("life.outside_load_kind", "Outside activity")
    out_col = f"{ok} load"
    show = df.rename(columns={"Outside load": out_col}).copy()
    cols = ["Status", "Player", "Position", "Class", "Wellness", "Sleep h", "Reasons", "Note", "Week load", "Change %", out_col] + \
           [k for k in sport.TEAM_COLUMNS if k in show.columns]
    show = show[cols]
    show["Note"] = show["Note"].fillna("")
    for col in ["Wellness", "Sleep h", "Week load", "Change %", out_col] + list(sport.TEAM_COLUMNS):
        if col in show.columns:
            show[col] = pd.to_numeric(show[col], errors="coerce")

    def color(v):
        bg, fg = theme.STATUS_COLORS.get(v, ("", ""))
        return f"background-color: {bg}; color: {fg}; font-weight: 700" if bg else ""
    fmt = {"Wellness": "{:.0f}", "Sleep h": "{:.1f}", "Change %": "{:+.0f}%"}
    fmt.update(sport.TEAM_COLUMNS)
    sty = show.style.map(color, subset=["Status"]).format(fmt, na_rep="")
    st.dataframe(sty, hide_index=True, width="stretch", height=min(720, 38 + 35 * len(show)),
                 column_config={"Reasons": st.column_config.TextColumn(width="large"), "Note": st.column_config.TextColumn(width="large")})
    missing = df[df["Status"] == "NO CHECK IN"]["Player"].tolist()
    if missing:
        st.caption("Not checked in yet: " + ", ".join(missing))

    st.markdown("#### Staff notes for today")
    st.caption("Anything the staff should know today. Notes are saved by date, every coach sees them on any device, and the AI staff brief takes them into account.")
    notes_key = f"staff_notes_{day.isoformat()}"
    saved_notes = db.get_setting(notes_key, "") or ""
    with st.form("staff_notes_form"):
        notes = st.text_area("Staff notes", value=saved_notes, max_chars=2000, height=110, label_visibility="collapsed",
                             placeholder=team_profile.get("life.staff_note_placeholder", ""))
        if st.form_submit_button("Save staff notes"):
            db.set_setting(notes_key, notes.strip())
            st.success("Staff notes saved.")

    st.markdown("#### Staff brief")
    st.caption(f"{team_profile.get('app.name')} writes a short summary of today's team readiness, including your staff notes. Tap the button and wait about 10 seconds.")
    if ai.available():
        if st.button("Create AI staff brief", key="brief"):
            rows = "\n".join(
                f"{r['Player']} ({r['Position']}, {r['Class']}): {r['Status']}. {r['Reasons']}. Note: {r['Note']}. "
                f"Week load {r['Week load']} ({ok.lower()} {r['Outside load']}); {sport.brief_line(r)}"
                for _, r in df.iterrows())
            with st.spinner("Writing the brief..."):
                st.session_state["brief_text"] = ai.staff_brief(engine.pretty_md(md), rows, db.get_setting(notes_key, "") or "")
        if st.session_state.get("brief_text"):
            st.markdown(st.session_state["brief_text"])
    else:
        st.caption("Add an Anthropic API key in the app secrets to turn on the AI staff brief and note translation.")


def detail_tab(day):
    players = db.players_df()
    if players.empty:
        st.info("No players yet.")
        return
    name = st.selectbox("Player", players["name"].tolist(), key="detail_pick")
    p = players[players["name"] == name].iloc[0].to_dict()
    st.caption(f"{p['position']}  |  {p['class_year']}  |  Roster status: {p['status']}  |  Code {p['code']}")
    rec = db.checkins_df(p["id"], day)
    rec = rec[rec["day"] == day]
    if rec.empty:
        st.info("No check in today.")
    else:
        ui_player.show_plan(rec.iloc[-1])
        note = rec.iloc[-1]["note"]
        if isinstance(note, str) and note.strip():
            st.markdown("**Her note:**")
            st.text(note)
    ui_player.trends(p, day)


def loads_tab(day):
    sport = team_profile.sport()
    players = db.players_df()
    st.markdown("#### Team hours this week (estimate)")
    hours, days_off, start = services.team_hours(day, sport)
    phase = services.season_phase()
    in_season = phase.startswith("In season") or phase.startswith("Nonchampionship")
    limit = team_profile.get("ncaa.in_season_hours" if in_season else "ncaa.out_of_season_hours")
    need_off = team_profile.get("ncaa.in_season_days_off" if in_season else "ncaa.out_of_season_days_off", 1)
    summer = phase.startswith("Summer")
    c1, c2 = st.columns(2)
    c1.metric(f"Countable hours since {start.strftime('%a %b %d')}", f"{hours:g}" + ("" if summer or not limit else f" of {limit}"))
    c2.metric("Days with no team activity, last 7 days", days_off)
    if not summer and limit and hours > limit:
        st.error(f"Logged team hours ({hours:g}) are above the {limit} hour weekly limit for this phase. Check with compliance.")
    elif not summer and days_off < (need_off or 0):
        st.warning(f"Fewer than {need_off} day(s) with no team activity in the last 7 days. Check the required day off with compliance.")
    st.caption(f"Phase: {phase} (change it in Settings). Estimate only, from team sessions logged in Enter data plus "
               f"{team_profile.get('ncaa.competition_day_hours', 3)} hours for each match day. Your compliance office's records are official.")

    loads = db.loads_df(since=day - timedelta(days=27))
    if loads.empty:
        st.info("No session ratings yet.")
        return
    loads = loads.merge(players[["id", "name"]], left_on="player_id", right_on="id", how="left")
    this = loads[loads["day"] > day - timedelta(days=7)]
    last = loads[(loads["day"] <= day - timedelta(days=7)) & (loads["day"] > day - timedelta(days=14))]
    if this.empty:
        st.info("No sessions in the last 7 days.")
        return
    t = this.pivot_table(index="name", columns="kind", values="load", aggfunc="sum").fillna(0).astype(int)
    kinds = [k for k in t.columns]
    t["This week"] = t[kinds].sum(axis=1)
    lw = last.groupby("name")["load"].sum()
    t["Last week"] = lw.reindex(t.index).fillna(0).astype(int)
    t["Change %"] = ((t["This week"] / t["Last week"].replace(0, pd.NA) - 1) * 100).astype("Float64").round()
    t.index.name = "Player"
    st.markdown("#### Last 7 days, load units (minutes times rating)")
    st.dataframe(t.sort_values("This week", ascending=False), width="stretch",
                 column_config={"Change %": st.column_config.NumberColumn(format="%d%%")})
    st.caption(f"Amber flag when this week is more than {int((engine.LOAD_SPIKE - 1) * 100)}% above last week (starting point, Section 7.3).")
    pal = ui_player.kind_palette()
    ks = [k for k in pal if k in t.columns]
    if ks:
        st.bar_chart(t[ks], height=max(260, 24 * len(t)), horizontal=True, color=[pal[k] for k in ks])
    loads["week"] = loads["day"].apply(lambda d: d - timedelta(days=d.weekday()))
    team = loads.pivot_table(index="week", columns="kind", values="load", aggfunc="sum").fillna(0) / max(1, players["id"].nunique())
    tk = [k for k in pal if k in team.columns]
    if tk:
        st.markdown("#### Team average weekly load by type")
        st.bar_chart(team[tk].round(), height=260, color=[pal[k] for k in tk])


def entry_tab(day):
    sport = team_profile.sport()
    players = db.players_df()
    active = players[players["status"] != "Inactive"]
    if active.empty:
        st.info("Add players first.")
        return
    st.markdown("#### Team session")
    st.caption("Log a practice or lift for everyone who attended. Players can add or adjust their own rating in the app.")
    with st.form("team_session"):
        c1, c2, c3 = st.columns(3)
        sd = c1.date_input("Date", value=day, key="ts_day")
        kind = c2.selectbox("Type", sport.TEAM_SESSION_KINDS, key="ts_kind")
        mins = c3.number_input("Minutes", 10, 240, 90, 5, key="ts_min")
        rpe = st.slider("Typical rating for the group (0 to 10)", 0, 10, 6, key="ts_rpe")
        extra = sport.team_session_fields(st)
        who = st.multiselect("Who attended", active["name"].tolist(), default=active["name"].tolist(), key="ts_who")
        if st.form_submit_button("Save team session"):
            for n in who:
                pid = int(active[active["name"] == n]["id"].iloc[0])
                db.add_load(pid, sd, kind, f"Team {kind.lower()}", int(mins), int(rpe))
            msg = sport.team_session_hook(active[active["name"].isin(who)], sd, kind, int(mins), extra)
            st.success(f"Saved for {len(who)} players." + (f" {msg}" if msg else ""))

    sport.entry_ui(day, active, services.match_days())

    st.markdown("#### Countermovement jump tests")
    st.caption("Optional readiness test: best of three jumps on a jump mat or force plate, same time of day each week.")
    jday = st.date_input("Test date", value=day, key="j_day")
    j = db.jumps_df()
    curj = j[j["day"] == jday].set_index("player_id")["height_cm"] if not j.empty else pd.Series(dtype=float)
    jg = pd.DataFrame({"id": active["id"], "Player": active["name"], "Jump height (cm)": [curj.get(i) for i in active["id"]]})
    jed = st.data_editor(jg, hide_index=True, disabled=["id", "Player"], column_config={"id": None}, key=f"j_ed_{jday}")
    if st.button("Save jump tests", key="j_save"):
        for _, r in jed.iterrows():
            v = r["Jump height (cm)"]
            db.upsert_jump(int(r["id"]), jday, float(v) if pd.notna(v) and v else None)
        st.success("Jump tests saved.")


def roster_tab():
    sport = team_profile.sport()
    classes = team_profile.get("roster.classes", ["Freshman", "Sophomore", "Junior", "Senior", "Graduate"])
    players = db.players_df()
    st.markdown("#### Add a player")
    with st.form("add_player", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Name")
        pos = c2.selectbox("Position", sport.POSITIONS)
        cls = c3.selectbox("Class", classes)
        if st.form_submit_button("Add player"):
            if name.strip():
                code = db.add_player(name, pos, cls)
                st.success(f"Added {name}. Her code is **{code}**.")
                st.rerun()
            else:
                st.error("Enter a name.")
    if players.empty:
        return
    st.markdown("#### Roster")
    st.caption("Edit position, class, or roster status in the table, then save. Give each player her code privately.")
    ed = st.data_editor(players[["id", "name", "position", "class_year", "status", "code"]], hide_index=True,
                        disabled=["id", "code"], key="roster_ed",
                        column_config={"id": None, "name": "Name",
                                       "position": st.column_config.SelectboxColumn("Position", options=sport.POSITIONS),
                                       "class_year": st.column_config.SelectboxColumn("Class", options=classes),
                                       "status": st.column_config.SelectboxColumn("Roster status", options=ROSTER_STATUS),
                                       "code": "Code"})
    c1, c2 = st.columns(2)
    if c1.button("Save roster changes", key="roster_save"):
        for _, r in ed.iterrows():
            db.update_player(int(r["id"]), name=r["name"], position=r["position"], class_year=r["class_year"], status=r["status"])
        st.success("Roster saved.")
    c2.download_button("Download codes (CSV)", players[["name", "code"]].to_csv(index=False),
                       f"{team_profile.get('app.name', 'team').lower()}_player_codes.csv", "text/csv")
    with st.expander("Reset a code or remove a player"):
        who = st.selectbox("Player", players["name"].tolist(), key="rm_pick")
        pid = int(players[players["name"] == who]["id"].iloc[0])
        c1, c2 = st.columns(2)
        if c1.button("Give her a new code", key="newcode"):
            code = db.new_code()
            db.update_player(pid, code=code)
            st.success(f"New code for {who}: **{code}**")
        if c2.button("Remove player and all her data", key="rmplayer"):
            db.delete_player(pid)
            st.rerun()


def calendar_tab(day):
    kinds = BASE_EVENT_KINDS[:1] + list(team_profile.get("calendar.extra_kinds", [])) + BASE_EVENT_KINDS[1:]
    st.markdown("#### Add to the calendar")
    st.caption("Matches drive the match day labels and the weekly template. On a tournament day, add one Match entry for each match. "
               "Mark days off, exams, and travel so they show on the plan.")
    with st.form("event", clear_on_submit=True):
        c1, c2, c3 = st.columns([1, 1, 2])
        d = c1.date_input("Date", value=day)
        k = c2.selectbox("Type", kinds)
        lab = c3.text_input("Label", placeholder="vs opponent (home) or at opponent")
        if st.form_submit_button("Add"):
            db.add_event(d, k, lab)
            st.rerun()
    ev = db.events_df()
    if ev.empty:
        return
    ev = ev.sort_values("day")
    upcoming = ev[ev["day"] >= day - timedelta(days=14)]
    for _, r in upcoming.iterrows():
        c1, c2 = st.columns([6, 1])
        c1.write(f"**{r['day'].strftime('%a %b %d')}**  |  {r['kind']}  |  {r['label'] or ''}")
        if c2.button("Delete", key=f"ev_{r['id']}"):
            db.delete_event(int(r["id"]))
            st.rerun()


def settings_tab():
    sport = team_profile.sport()
    st.markdown("#### Season phase")
    cur = services.season_phase()
    ph = st.selectbox("Current phase (sets the weekly hour limit shown in Loads)", PHASES,
                      index=PHASES.index(cur) if cur in PHASES else 0, key="phase")
    if st.button("Save phase", key="phase_save"):
        db.set_setting("season_phase", ph)
        st.success("Saved.")

    sp = team_profile.get("special_period")
    if sp:
        st.markdown(f"#### {sp['name']}")
        cur = db.get_setting(sp["end_setting"])
        bd = st.date_input(f"{sp['end_label']} ({sp['name']} plan applies until this date)",
                           value=date.fromisoformat(cur) if cur else None, key="special_end")
        if st.button(f"Save {sp['end_label']}", key="special_save") and bd:
            db.set_setting(sp["end_setting"], bd.isoformat())
            st.success("Saved.")

    st.markdown("#### Decision rule starting points")
    st.write(f"""
- Amber when wellness is {engine.WELLNESS_DROP} or more points below the player's 4 week average, soreness is 1 or 2, sleep is poor two days running, sleep is under {engine.SHORT_SLEEP_HOURS:g} hours, any pain under {engine.PAIN_RED} of 10, one jump test below normal, or weekly load is more than {int((engine.LOAD_SPIKE - 1) * 100)}% above last week.
- Red when the player feels ill, pain is {engine.PAIN_RED} of 10 or higher, two jump tests in a row are below normal with low wellness, or the note describes a medical red flag.
{sport.rules_text()}
""")
    st.caption("These follow Section 7.3 of the SPAC plan. Calibrate them with SPAC after six to eight weeks of data.")
    sport.settings_ui()

    st.markdown("#### AI")
    st.write("Connected." if ai.available() else "Not connected. Notes are read with keyword matching until an Anthropic API key is added.")
    with st.expander("AI connection check"):
        try:
            names = sorted(st.secrets.keys())
        except Exception:
            names = []
        key = ai._get_key() or ""
        st.write("Secret names the app can see: " + (", ".join(names) if names else "none"))
        st.write(f"ANTHROPIC_API_KEY found: {'yes' if key else 'no'}"
                 + (f"  |  starts with sk-ant-: {'yes' if key.startswith('sk-ant-') else 'no'}  |  length: {len(key)} characters" if key else ""))
        if key and st.button("Test the AI connection", key="ai_test"):
            with st.spinner("Contacting Claude..."):
                try:
                    reply = ai._call("Reply with the single word OK.", max_tokens=1000)
                    st.success(f"The AI answered: {reply}")
                except Exception as e:
                    msg = str(e).replace(key, "[key hidden]")[:300]
                    st.error(f"The AI call failed: {type(e).__name__}. {msg}")

    st.markdown("#### Data and security")
    st.write(f"Database: {db.backend()}")
    st.write(f"Team profile: {team_profile.profile_name()}  |  Sport: {sport.NAME}  |  Time zone: "
             f"{services.secret('TEAM_TIMEZONE') or team_profile.get('team.timezone')}")
    st.write("Staff PIN: " + ("still the default, change it in the secrets" if str(services.secret('COACH_PIN', DEFAULT_PIN)) == DEFAULT_PIN else "set"))
    st.download_button("Download all team data (CSV files in a zip, without player codes)", db.export_zip(),
                       f"{team_profile.get('app.name', 'team').lower()}_data_{services.today().isoformat()}.zip", "application/zip")

    if services.pilot_mode():
        st.markdown("#### Demo data")
        st.caption("Pilot mode only. Loads a made up roster with three weeks of history so you can try every screen.")
        if st.button("Load demo data", key="demo"):
            import demo
            with st.spinner("Creating demo roster and history..."):
                demo.seed(services.today())
            st.success("Demo data loaded.")
            st.rerun()
    st.markdown("#### Erase all data")
    with st.expander("Erase every player, check in, load, and calendar entry"):
        st.warning("This cannot be undone. Download the data first if you may need it.")
        typed = st.text_input("Type ERASE to confirm", key="wipe_confirm")
        if st.button("Erase everything", key="wipe", disabled=typed.strip() != "ERASE"):
            db.wipe_all()
            st.success("All data erased.")
            st.rerun()
