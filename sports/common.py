"""Pieces shared by every sport: match day labels and small helpers."""
from datetime import timedelta

import pandas as pd


def md_label(today, match_days, recovery_days=2):
    """Return (label, detail) for today relative to the team's match days.

    recovery_days is how many labelled recovery days follow a match (MD+1, MD+2)
    before the countdown to the next match (MD-4 ... MD-1) takes over.
    """
    match_days = sorted(set(match_days))
    if not match_days:
        return "NOEVENTS", None
    if today in match_days:
        return "MD", None
    past = [d for d in match_days if d < today]
    future = [d for d in match_days if d > today]
    days_since = (today - past[-1]).days if past else None
    days_to = (future[0] - today).days if future else None
    if recovery_days >= 1 and days_since == 1 and (days_to is None or days_to >= 2):
        return "MD+1", {"days_to": days_to}
    if recovery_days >= 2 and days_since == 2 and (days_to is None or days_to >= 3):
        return "MD+2", {"days_to": days_to}
    if days_to is not None and days_to <= 4:
        return f"MD-{days_to}", {"days_since": days_since}
    if days_to is not None and days_to <= 6:
        return "MD-4", {"days_since": days_since}
    return "TRAIN", None


def pretty_md(label):
    if label.startswith("MD+"):
        return f"MD plus {label[3:]}"
    if label.startswith("MD-"):
        return f"MD minus {label[3:]}"
    if label in ("TRAIN", "NOEVENTS"):
        return "Training day"
    if label == "DAYOFF":
        return "Day off"
    return label


def focus_for(md_focus, md):
    if md in md_focus:
        return md_focus[md]
    if md.startswith("MD-"):
        return md_focus["MD-4"]
    return md_focus["TRAIN"]


def window_sum(df, col, today, start_back, end_back):
    """Sum df[col] for days in (today - start_back, today - end_back]."""
    if df is None or df.empty:
        return 0
    m = (df["day"] > today - timedelta(days=start_back)) & (df["day"] <= today - timedelta(days=end_back))
    return int(pd.to_numeric(df.loc[m, col], errors="coerce").fillna(0).sum())
