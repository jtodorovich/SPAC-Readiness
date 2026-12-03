"""Shared rules engine and AI parsing (these mirror the original CADENCE checks). Run with:  python -m pytest -q"""
from datetime import date, timedelta

import pandas as pd

import ai
import engine
import team_profile
from sports import soccer, volleyball

D = date(2026, 9, 9)
BASE = dict(fatigue=4, sleep_quality=4, soreness=4, stress=4, mood=4, sleep_hours=8, pain=False, ill=False)


def hist(n=10):
    return pd.DataFrame([dict(day=D - timedelta(days=i + 1), fatigue=4, sleep_quality=4, soreness=4, stress=4, mood=4) for i in range(n)])


def test_green():
    assert engine.assess(BASE, hist(), None, None, {"factors": []}, D)[0] == "GREEN"


def test_wellness_drop_amber():
    c = dict(BASE, fatigue=3, stress=3, mood=3)  # total 17, 3 below 20
    assert engine.assess(c, hist(), None, None, {"factors": []}, D)[0] == "AMBER"


def test_ill_red():
    assert engine.assess(dict(BASE, ill=True), hist(), None, None, {"factors": []}, D)[0] == "RED"


def test_pain_levels():
    assert engine.assess(dict(BASE, pain=True, pain_level=4), hist(), None, None, {"factors": []}, D)[0] == "AMBER"
    assert engine.assess(dict(BASE, pain=True, pain_level=8), hist(), None, None, {"factors": []}, D)[0] == "RED"


def test_all_nighter_note_amber():
    f = ai._fallback("I stayed up all night studying for my physics exam")
    s, _ = engine.assess(BASE, hist(), None, None, f, D)
    assert s == "AMBER" and any(x["type"] == "sleep_loss" for x in f["factors"])


def test_bone_pain_red():
    f = ai._fallback("my left shin has been sore for a week and hurts when I run")
    assert engine.assess(BASE, hist(), None, None, f, D)[0] == "RED"


def test_crisis_flag():
    f = ai._fallback("honestly I want to die")
    assert f["safety"] == "crisis"
    prof = team_profile.load("vmi_soccer")
    _, out = engine.recommendations("GREEN", [], f, BASE, {"status": "Active", "class_year": "Third Class"}, "MD-3",
                                    {"last_match_minutes": 80, "days_since_speed": 2}, D, None, False, prof, soccer)
    assert any("988" in s for s in out["support"])


def test_load_spike():
    rows = [dict(day=D - timedelta(days=i), kind="Soccer", load=700) for i in range(0, 7)] + \
           [dict(day=D - timedelta(days=i), kind="Soccer", load=400) for i in range(7, 14)]
    assert engine.assess(BASE, hist(), pd.DataFrame(rows), None, {"factors": []}, D)[0] == "AMBER"


def test_soccer_md_labels_unchanged():
    m = [date(2026, 9, 6), date(2026, 9, 10), date(2026, 9, 13), date(2026, 9, 20)]
    lab = [soccer.md_label(date(2026, 9, d), m)[0] for d in range(6, 21)]
    assert lab == ["MD", "MD+1", "MD-2", "MD-1", "MD", "MD+1", "MD-1", "MD", "MD+1", "MD+2", "MD-4", "MD-3", "MD-2", "MD-1", "MD"]


def test_volleyball_weekend_labels():
    # Friday and Saturday matches each week
    m = [date(2026, 9, 11), date(2026, 9, 12), date(2026, 9, 18), date(2026, 9, 19)]
    lab = [volleyball.md_label(date(2026, 9, d), m)[0] for d in range(11, 20)]
    assert lab == ["MD", "MD", "MD+1", "MD-4", "MD-3", "MD-2", "MD-1", "MD", "MD"]


def test_ai_json_parse(monkeypatch):
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "_call", lambda *a, **k: '```json\n{"factors":[{"type":"sleep_loss","severity":3,"summary":"Up all night"}],"safety":"none","extra_load":{"activity":"sand volleyball","minutes":90,"rpe":6},"summary":"x"}\n```')
    out = ai.interpret_note("stayed up all night, sand volleyball after")
    assert out["source"] == "ai" and out["factors"][0]["severity"] == 3 and out["extra_load"]["minutes"] == 90


def test_ai_cannot_downgrade_crisis(monkeypatch):
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "_call", lambda *a, **k: '{"factors":[],"safety":"none","extra_load":null,"summary":""}')
    assert ai.interpret_note("I want to hurt myself")["safety"] == "crisis"


def test_ai_failure_falls_back(monkeypatch):
    monkeypatch.setattr(ai, "available", lambda: True)

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(ai, "_call", boom)
    out = ai.interpret_note("fever and chills")
    assert out["source"] == "keywords" and out["factors"][0]["type"] == "illness_symptoms"


def test_prompts_carry_team_context(monkeypatch):
    seen = {}
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "_call", lambda prompt, **k: seen.setdefault("p", prompt) and '{"factors":[],"safety":"none","extra_load":null,"summary":""}')
    monkeypatch.setenv("TEAM_PROFILE", "uwf_volleyball")
    ai.interpret_note("long bus ride")
    assert "University of West Florida" in seen["p"] and "military" not in seen["p"]
