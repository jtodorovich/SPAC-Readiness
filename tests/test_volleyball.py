"""Volleyball specific rules: jump estimates, counted jumps, spikes, pain advice."""
from datetime import date, timedelta

import pandas as pd

from sports import volleyball as vb

D = date(2026, 9, 16)


def test_estimates_by_position():
    r = vb.DEFAULT_RATES
    assert vb.practice_estimate("Middle Blocker", 120, 1.0, r) == 100
    assert vb.practice_estimate("Libero", 120, 1.0, r) == 10
    assert vb.match_estimate("Setter", 4, r) == 80


def test_device_count_replaces_estimate_for_same_session():
    jc = pd.DataFrame([
        dict(player_id=1, day=D, source="estimate", label="Practice", jumps=100),
        dict(player_id=1, day=D, source="device", label="Practice", jumps=140),
        dict(player_id=1, day=D, source="estimate", label="Match", jumps=60),
    ])
    out = vb.daily_jumps(jc)
    assert int(out.iloc[0]["jumps"]) == 200  # 140 counted practice + 60 estimated match


def test_jump_spike_rule():
    assert vb.assess_extra({"jumps_this_week": 520, "jumps_last_week": 380}, D)[0][0] == "AMBER"
    assert vb.assess_extra({"jumps_this_week": 450, "jumps_last_week": 380}, D) == []
    assert vb.assess_extra({"jumps_this_week": 300, "jumps_last_week": 100}, D) == []  # too little last week to judge


def test_knee_pain_advice_and_two_matches():
    out = {"adjust": [], "recover": [], "support": []}
    vb.recommend_extra("AMBER", "MD", {"matches_today": 2}, {"pain": True, "pain_location": "Knee (front)"}, out)
    assert out["adjust"][0].startswith("Knee") and out["recover"][0].startswith("Two matches")


def test_compensatory_after_few_sets():
    out = {"adjust": [], "recover": [], "support": []}
    vb.recommend_extra("GREEN", "MD-4", {"recent_match": True, "recent_sets": 0}, {}, out)
    assert any("compensatory" in a for a in out["adjust"])


def test_upload_name_matching():
    active = pd.DataFrame({"id": [1, 2, 3], "name": ["Camila Reyes", "Ivy Calloway", "Maya Sorensen"], "position": ["Outside Hitter", "Middle Blocker", "Libero"]})
    csv = b"Player,SP,TA,Serves\nReyes, Camila,4,38,12\nIvy Calloway,4,22,9\nSomeone Else,3,1,1\n"
    csv = b'Player,SP,TA,Serves\n"Reyes, Camila",4,38,12\nIvy Calloway,4,22,9\nSomeone Else,3,1,1\n'
    parsed, unmatched = vb.parse_upload(csv, active, ["sets"])
    assert set(parsed["id"]) == {1, 2} and unmatched == ["Someone Else"] and int(parsed.set_index("id").loc[1, "attacks"]) == 38
