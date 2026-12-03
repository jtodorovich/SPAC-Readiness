"""Team profiles: everything that differs from one school and sport to the next.

Each team's app runs the same code. A profile file in profiles/ (for example
profiles/uwf_volleyball.toml) sets the app name, school, sport, colors, time zone,
class years, campus context for the AI, and the demo roster. The Streamlit secret
TEAM_PROFILE chooses which file a deployment uses.
"""
import os
import re
import tomllib
from functools import lru_cache
from pathlib import Path

PROFILE_DIR = Path(__file__).parent / "profiles"
DEFAULT_PROFILE = "uwf_volleyball"


def _secret(name, default=None):
    try:
        import streamlit as st
        v = st.secrets.get(name)
        if v is not None:
            return v
    except Exception:
        pass
    return os.environ.get(name, default)


def available_profiles():
    return sorted(p.stem for p in PROFILE_DIR.glob("*.toml") if not p.stem.startswith("_"))


def profile_name():
    name = str(_secret("TEAM_PROFILE", DEFAULT_PROFILE)).strip()
    if not re.fullmatch(r"[a-z0-9_]+", name) or not (PROFILE_DIR / f"{name}.toml").exists():
        raise ValueError(f"TEAM_PROFILE '{name}' was not found. Choose one of: {', '.join(available_profiles())}")
    return name


def load(name=None):
    return _load(name or profile_name())


@lru_cache(maxsize=8)
def _load(name):
    with open(PROFILE_DIR / f"{name}.toml", "rb") as f:
        data = tomllib.load(f)
    data["_name"] = name
    _check(data)
    return data


REQUIRED = {
    "app": ["name", "full_name", "tagline"],
    "team": ["school", "short", "team", "sport", "timezone", "built_by"],
    "colors": ["primary", "accent", "highlight"],
}


def _check(p):
    missing = [f"{sec}.{k}" for sec, keys in REQUIRED.items() for k in keys if k not in p.get(sec, {})]
    if missing:
        raise ValueError(f"Profile {p.get('_name')} is missing: {', '.join(missing)}")


def get(path, default=None, name=None):
    """get('team.school') reads one value from the active profile."""
    cur = load(name)
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def sport():
    from sports import get_sport
    return get_sport(get("team.sport"))
