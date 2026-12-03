"""Daily readiness and training guidance for college teams, built by the UWF Sport Performance Analytics Center (SPAC).

One codebase serves every team. The TEAM_PROFILE secret picks the team (for example
uwf_volleyball for ARGOS, vmi_soccer for CADENCE), and each team's app has its own database.
Run locally with:  streamlit run app.py
"""
import hmac
import time

import streamlit as st

import team_profile

try:
    PROFILE = team_profile.load()
except Exception as e:  # a missing or broken profile should explain itself
    st.set_page_config(page_title="Setup needed")
    st.error(f"The team profile could not be loaded. {e}")
    st.stop()

st.set_page_config(page_title=PROFILE["app"]["name"], page_icon=PROFILE["app"].get("icon", "🏅"), layout="wide",
                   initial_sidebar_state="collapsed")

import db  # noqa: E402
import services  # noqa: E402
import theme  # noqa: E402

theme.inject()

try:
    db.get_engine(services.secret("DATABASE_URL"), services.secret("DB_SCHEMA"))
except Exception as e:
    st.error(f"{PROFILE['app']['name']} could not reach its database. Check DATABASE_URL in the app secrets. "
             f"(Details: {type(e).__name__})")
    st.stop()


def coach_pin():
    return str(services.secret("COACH_PIN", "coach2026"))


def landing():
    app = PROFILE["app"]
    team = PROFILE["team"]
    theme.hero(team.get("built_by", "").upper(), app["name"], f"{app['full_name']}  |  {team['short']} {team['team']}")
    if services.pilot_mode():
        theme.pilot_banner()
    tries = st.session_state.get("tries", 0)
    locked = tries >= 6 and time.time() - st.session_state.get("last_try", 0) < 60
    who = st.radio("I am a", ["Player", "Coach or staff"], horizontal=True, key="who")
    if who == "Player":
        with st.form("player_login"):
            code = st.text_input("Your player code", max_chars=8, placeholder="e.g. K7M2QX", value=st.query_params.get("code", ""))
            go = st.form_submit_button("Open my plan", width="stretch")
        if go and not locked:
            p = db.player_by_code(code)
            if p and p["status"] != "Inactive":
                st.session_state.update(role="player", player_id=p["id"], tries=0)
                st.rerun()
            else:
                st.session_state.update(tries=tries + 1, last_try=time.time())
                st.error("That code was not found. Check it with your coach.")
    else:
        with st.form("coach_login"):
            pin = st.text_input("Staff PIN", type="password")
            go = st.form_submit_button("Open the team dashboard", width="stretch")
        if go and not locked:
            if hmac.compare_digest(pin.strip(), coach_pin()):
                st.session_state.update(role="coach", tries=0)
                st.rerun()
            else:
                st.session_state.update(tries=tries + 1, last_try=time.time())
                st.error("That PIN is not correct.")
    if locked:
        st.warning("Too many tries. Wait a minute and try again.")
    st.caption(f"Tip: on a phone, open this page in your browser and choose **Add to Home Screen** so {app['name']} opens like an app.")


role = st.session_state.get("role")
if role == "player":
    import ui_player
    players = db.players_df()
    row = players[players["id"] == st.session_state.get("player_id")]
    if row.empty:
        st.session_state.pop("role", None)
        st.rerun()
    ui_player.render(row.iloc[0].to_dict())
elif role == "coach":
    import ui_coach
    ui_coach.render()
else:
    landing()
