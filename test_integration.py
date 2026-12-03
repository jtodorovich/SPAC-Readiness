"""Run the whole pipeline on a throwaway database for each team profile."""
from datetime import date, timedelta

import pandas as pd
import pytest

import db
import demo
import engine
import services
import team_profile

TODAY = date(2026, 10, 14)  # a Wednesday


@pytest.mark.parametrize("name", ["uwf_volleyball", "vmi_soccer"])
def test_demo_and_dashboard(team, name):
    team(name)
    assert team_profile.profile_name() == name
    demo.seed(TODAY)
    sport = team_profile.sport()
    players = db.players_df()
    assert len(players) == len(team_profile.get("demo.names"))
    md, _ = services.md_for(TODAY, sport)
    df = engine.team_table(players, db.checkins_df(since=TODAY - timedelta(days=35)), db.loads_df(since=TODAY - timedelta(days=21)),
                           TODAY, md, sport, team_profile.get("life.outside_load_kind"))
    assert {"RED", "AMBER", "GREEN"} <= set(df["Status"])
    for col in sport.TEAM_COLUMNS:
        assert col in df.columns
    hours, days_off, _ = services.team_hours(TODAY, sport)
    assert hours >= 0 and 0 <= days_off <= 7
    assert len(db.export_zip()) > 500


def test_volleyball_specifics(team):
    team("uwf_volleyball")
    demo.seed(TODAY)
    df = engine.team_table(db.players_df(), db.checkins_df(since=TODAY - timedelta(days=35)), db.loads_df(since=TODAY - timedelta(days=21)),
                           TODAY, services.md_for(TODAY)[0], team_profile.sport(), "Outside activity")
    row = lambda n: df[df["Player"] == n].iloc[0]  # noqa: E731
    assert row("Delaney Brooks")["Status"] == "RED"              # ill
    assert row("Kendall Marsh")["Status"] == "AMBER"             # knee pain 4 of 10
    assert row("Camila Reyes")["Status"] == "AMBER"              # 4 hours of sleep
    assert "Jumps this week up" in row("Ivy Calloway")["Reasons"]  # spike player
    assert df["Jumps 7d"].max() > 0 and df["Sets 7d"].max() > 0
    plan = db.checkins_df(db.players_df().set_index("name").loc["Kendall Marsh", "id"], TODAY)
    assert "Knee:" in plan.iloc[-1]["message"]
    # outside activity from a note becomes a load
    fl = db.loads_df(since=TODAY)
    assert (fl["activity"].str.startswith("From note:")).sum() == 0  # keyword fallback has no minutes, so no load is invented


def test_match_stats_write_jumps_and_load(team):
    from sports import volleyball as vb
    team("uwf_volleyball")
    db.add_player("Test Middle", "Middle Blocker", "Junior")
    active = db.players_df()
    pid = int(active.iloc[0]["id"])
    vb.save_match_stats(TODAY, [{"id": pid, "sets": 4, "attacks": 20, "serves": 10}], active, True, 25, 7)
    vb.save_match_stats(TODAY, [{"id": pid, "sets": 4, "attacks": 20, "serves": 10}], active, True, 25, 7)  # saving twice does not double
    jc = db.jump_counts_df(pid=pid)
    assert int(jc["jumps"].sum()) == 80
    ld = db.loads_df(pid)
    assert len(ld) == 1 and int(ld.iloc[0]["load"]) == 700


def test_day_off_event(team):
    team("uwf_volleyball")
    db.add_event(TODAY + timedelta(days=3), "Match", "vs FGCU")
    db.add_event(TODAY, "Day off", "")
    assert services.md_for(TODAY)[0] == "DAYOFF"


def test_profiles_complete():
    for name in team_profile.available_profiles():
        p = team_profile.load(name)
        sport = team_profile.get_sport_for(p) if hasattr(team_profile, "get_sport_for") else None
        assert p["demo"]["names"] and p["roster"]["classes"]
        from sports import get_sport
        s = get_sport(p["team"]["sport"])
        assert set(p["demo"]["positions"]) <= set(s.POSITIONS)
        for k in p.get("keywords", []):
            import re
            re.compile(k["pattern"])
