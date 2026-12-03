"""Database layer, shared by every team.

Uses SQLAlchemy so the same code runs on a local SQLite file (for testing)
and on a hosted Postgres database such as Supabase (for real use).
Each team's app has its own database, so data never mixes between schools.
"""
import io
import json
import os
import re
import secrets as pysecrets
import zipfile
from datetime import datetime, timezone

import pandas as pd
import sqlalchemy as sa

def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L

metadata = sa.MetaData()

players = sa.Table(
    "players", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("code", sa.String(12), unique=True, nullable=False),
    sa.Column("name", sa.String(80), nullable=False),
    sa.Column("position", sa.String(30)),
    sa.Column("class_year", sa.String(20)),
    sa.Column("status", sa.String(20), default="Active"),  # Active, Injured, Inactive
    sa.Column("created_at", sa.DateTime, default=_now),
)

checkins = sa.Table(
    "checkins", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("fatigue", sa.Integer), sa.Column("sleep_quality", sa.Integer), sa.Column("soreness", sa.Integer),
    sa.Column("stress", sa.Integer), sa.Column("mood", sa.Integer),
    sa.Column("sleep_hours", sa.Float),
    sa.Column("pain", sa.Boolean, default=False), sa.Column("pain_location", sa.String(80)), sa.Column("pain_level", sa.Integer),
    sa.Column("ill", sa.Boolean, default=False),
    sa.Column("note", sa.Text),
    sa.Column("ai_factors", sa.Text),
    sa.Column("status", sa.String(10)),
    sa.Column("reasons", sa.Text),
    sa.Column("message", sa.Text),
    sa.Column("created_at", sa.DateTime, default=_now),
    sa.UniqueConstraint("player_id", "day", name="uq_checkin_player_day"),
)

loads = sa.Table(
    "loads", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("kind", sa.String(30), nullable=False),
    sa.Column("activity", sa.String(80)),
    sa.Column("minutes", sa.Integer, nullable=False),
    sa.Column("rpe", sa.Integer, nullable=False),
    sa.Column("load", sa.Integer, nullable=False),
    sa.Column("created_at", sa.DateTime, default=_now),
)

events = sa.Table(
    "events", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("kind", sa.String(20), nullable=False),
    sa.Column("label", sa.String(120)),
)

# Soccer: minutes played and top speed exposures
minutes_played = sa.Table(
    "minutes_played", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("minutes", sa.Integer, nullable=False),
    sa.UniqueConstraint("player_id", "day", name="uq_minutes_player_day"),
)

speed = sa.Table(
    "speed_exposures", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.UniqueConstraint("player_id", "day", name="uq_speed_player_day"),
)

# Every sport: countermovement jump tests (readiness)
jumps = sa.Table(
    "jumps", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("height_cm", sa.Float, nullable=False),
    sa.UniqueConstraint("player_id", "day", name="uq_jump_player_day"),
)

# Volleyball: jump counts (estimated or counted by a device) and match statistics
jump_counts = sa.Table(
    "jump_counts", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("source", sa.String(10), nullable=False),  # estimate or device
    sa.Column("label", sa.String(40), nullable=False),  # Practice, Match, ...
    sa.Column("jumps", sa.Integer, nullable=False),
)

match_stats = sa.Table(
    "match_stats", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("sets", sa.Integer, nullable=False),
    sa.Column("attacks", sa.Integer),
    sa.Column("serves", sa.Integer),
    sa.UniqueConstraint("player_id", "day", name="uq_matchstats_player_day"),
)

settings = sa.Table(
    "settings", metadata,
    sa.Column("key", sa.String(60), primary_key=True),
    sa.Column("value", sa.Text),
)

PLAYER_TABLES = (checkins, loads, minutes_played, speed, jumps, jump_counts, match_stats)

_engine = None


def get_engine(url=None, schema=None):
    """Create the engine once. url comes from Streamlit secrets or the environment.

    schema (optional, Postgres only) keeps this team's tables in their own named schema, so
    several teams can share one Supabase project while their data stays in separate tables.
    """
    global _engine
    if _engine is not None:
        return _engine
    url = url or os.environ.get("DATABASE_URL") or "sqlite:///readiness_local.db"
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        schema = None
    else:
        kwargs["connect_args"] = {"connect_timeout": 10}
    eng = sa.create_engine(url, **kwargs)
    if schema:
        schema = str(schema).strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", schema):
            raise ValueError("DB_SCHEMA must be lowercase letters, numbers, and underscores")
        with eng.begin() as c:
            c.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
        eng = eng.execution_options(schema_translate_map={None: schema})
    metadata.create_all(eng)
    _engine = eng
    return _engine


def reset_engine():
    global _engine
    if _engine is not None:
        getattr(_engine, "engine", _engine).dispose()
    _engine = None


def backend():
    """'Supabase Postgres' or 'local SQLite file', for the Settings status line."""
    eng = get_engine()
    if eng.dialect.name == "postgresql":
        sm = (eng.get_execution_options().get("schema_translate_map") or {}).get(None)
        return "Postgres (Supabase)" + (f", schema {sm}" if sm else "")
    return "local SQLite file (test only: data is lost when the app restarts)"


def _i(x):
    """Plain int for ids (pandas hands back numpy integers, which some database drivers reject)."""
    return None if x is None else int(x)


def _df(q):
    with get_engine().connect() as c:
        df = pd.read_sql(q, c)
    if not df.empty and "day" in df.columns:
        df["day"] = pd.to_datetime(df["day"]).dt.date
    return df


# ---------------- settings ----------------
def get_setting(key, default=None):
    with get_engine().connect() as c:
        row = c.execute(sa.select(settings.c.value).where(settings.c.key == key)).fetchone()
    return row[0] if row else default


def set_setting(key, value):
    with get_engine().begin() as c:
        exists = c.execute(sa.select(settings.c.key).where(settings.c.key == key)).fetchone()
        if exists:
            c.execute(settings.update().where(settings.c.key == key).values(value=str(value)))
        else:
            c.execute(settings.insert().values(key=key[:60], value=str(value)))


def get_json_setting(key, default=None):
    raw = get_setting(key)
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


# ---------------- players ----------------
def new_code(length=6):
    df = players_df()
    existing = set(df["code"]) if not df.empty else set()
    while True:
        code = "".join(pysecrets.choice(CODE_ALPHABET) for _ in range(length))
        if code not in existing:
            return code


def add_player(name, position, class_year, status="Active", code=None):
    code = (code or new_code()).upper()
    with get_engine().begin() as c:
        c.execute(players.insert().values(code=code, name=name.strip()[:80], position=(position or "")[:30],
                                          class_year=(class_year or "")[:20], status=status, created_at=_now()))
    return code


def update_player(pid, **vals):
    pid = _i(pid)
    for k, n in (("name", 80), ("position", 30), ("class_year", 20)):
        if k in vals and isinstance(vals[k], str):
            vals[k] = vals[k].strip()[:n]
    with get_engine().begin() as c:
        c.execute(players.update().where(players.c.id == pid).values(**vals))


def delete_player(pid):
    pid = _i(pid)
    with get_engine().begin() as c:
        for t in PLAYER_TABLES:
            c.execute(t.delete().where(t.c.player_id == pid))
        c.execute(players.delete().where(players.c.id == pid))


def players_df():
    return _df(sa.select(players).order_by(players.c.name))


def player_by_code(code):
    code = (code or "").strip().upper().replace(" ", "")
    if not code:
        return None
    with get_engine().connect() as c:
        row = c.execute(sa.select(players).where(players.c.code == code)).mappings().fetchone()
    return dict(row) if row else None


# ---------------- check ins ----------------
def save_checkin(pid, day, **vals):
    pid = _i(pid)
    for k in ("ai_factors", "reasons"):
        if k in vals and not isinstance(vals[k], str):
            vals[k] = json.dumps(vals[k])
    if isinstance(vals.get("pain_location"), str):
        vals["pain_location"] = vals["pain_location"][:80]
    with get_engine().begin() as c:
        c.execute(checkins.delete().where(sa.and_(checkins.c.player_id == pid, checkins.c.day == day)))
        c.execute(checkins.insert().values(player_id=pid, day=day, created_at=_now(), **vals))


def checkins_df(pid=None, since=None):
    pid = _i(pid)
    q = sa.select(checkins)
    if pid is not None:
        q = q.where(checkins.c.player_id == pid)
    if since is not None:
        q = q.where(checkins.c.day >= since)
    return _df(q.order_by(checkins.c.day))


# ---------------- session loads ----------------
def add_load(pid, day, kind, activity, minutes, rpe):
    pid = _i(pid)
    minutes = int(minutes); rpe = int(rpe)
    with get_engine().begin() as c:
        c.execute(loads.insert().values(player_id=pid, day=day, kind=kind[:30], activity=(activity or kind)[:80],
                                        minutes=minutes, rpe=rpe, load=minutes * rpe, created_at=_now()))


def delete_load(load_id, pid=None):
    pid = _i(pid)
    load_id = _i(load_id)
    cond = loads.c.id == load_id
    if pid is not None:
        cond = sa.and_(cond, loads.c.player_id == pid)
    with get_engine().begin() as c:
        c.execute(loads.delete().where(cond))


def delete_loads_like(pid, day, activity_pattern):
    """Remove loads whose activity matches a LIKE pattern (used so re-saving does not double count)."""
    pid = _i(pid)
    with get_engine().begin() as c:
        c.execute(loads.delete().where(sa.and_(loads.c.player_id == pid, loads.c.day == day,
                                               loads.c.activity.like(activity_pattern))))


def delete_note_loads(pid, day):
    delete_loads_like(pid, day, "From note:%")


def loads_df(pid=None, since=None):
    pid = _i(pid)
    q = sa.select(loads)
    if pid is not None:
        q = q.where(loads.c.player_id == pid)
    if since is not None:
        q = q.where(loads.c.day >= since)
    return _df(q.order_by(loads.c.day))


# ---------------- calendar ----------------
def add_event(day, kind, label=""):
    with get_engine().begin() as c:
        c.execute(events.insert().values(day=day, kind=kind[:20], label=(label or "")[:120]))


def delete_event(eid):
    eid = _i(eid)
    with get_engine().begin() as c:
        c.execute(events.delete().where(events.c.id == eid))


def events_df():
    return _df(sa.select(events).order_by(events.c.day))


# ---------------- soccer: minutes and top speed ----------------
def upsert_minutes(pid, day, mins):
    pid = _i(pid)
    with get_engine().begin() as c:
        c.execute(minutes_played.delete().where(sa.and_(minutes_played.c.player_id == pid, minutes_played.c.day == day)))
        if mins is not None:
            c.execute(minutes_played.insert().values(player_id=pid, day=day, minutes=int(mins)))


def minutes_df():
    return _df(sa.select(minutes_played))


def set_speed(pid, day, reached):
    pid = _i(pid)
    with get_engine().begin() as c:
        c.execute(speed.delete().where(sa.and_(speed.c.player_id == pid, speed.c.day == day)))
        if reached:
            c.execute(speed.insert().values(player_id=pid, day=day))


def speed_df():
    return _df(sa.select(speed))


# ---------------- jump tests (CMJ) ----------------
def upsert_jump(pid, day, height):
    pid = _i(pid)
    with get_engine().begin() as c:
        c.execute(jumps.delete().where(sa.and_(jumps.c.player_id == pid, jumps.c.day == day)))
        if height:
            c.execute(jumps.insert().values(player_id=pid, day=day, height_cm=float(height)))


def jumps_df():
    return _df(sa.select(jumps).order_by(jumps.c.day))


# ---------------- volleyball: jump counts and match stats ----------------
def set_jump_count(pid, day, source, label, count):
    """Replace the count for one player, day, source, and label. count None removes it."""
    pid = _i(pid)
    with get_engine().begin() as c:
        c.execute(jump_counts.delete().where(sa.and_(jump_counts.c.player_id == pid, jump_counts.c.day == day,
                                                     jump_counts.c.source == source, jump_counts.c.label == label[:40])))
        if count is not None:
            c.execute(jump_counts.insert().values(player_id=pid, day=day, source=source, label=label[:40], jumps=int(count)))


def jump_counts_df(since=None, pid=None):
    pid = _i(pid)
    q = sa.select(jump_counts)
    if since is not None:
        q = q.where(jump_counts.c.day >= since)
    if pid is not None:
        q = q.where(jump_counts.c.player_id == pid)
    return _df(q)


def upsert_match_stats(pid, day, sets, attacks=None, serves=None):
    pid = _i(pid)
    with get_engine().begin() as c:
        c.execute(match_stats.delete().where(sa.and_(match_stats.c.player_id == pid, match_stats.c.day == day)))
        if sets is not None:
            c.execute(match_stats.insert().values(player_id=pid, day=day, sets=int(sets),
                                                  attacks=None if attacks is None else int(attacks),
                                                  serves=None if serves is None else int(serves)))


def match_stats_df(since=None, pid=None):
    pid = _i(pid)
    q = sa.select(match_stats)
    if since is not None:
        q = q.where(match_stats.c.day >= since)
    if pid is not None:
        q = q.where(match_stats.c.player_id == pid)
    return _df(q)


# ---------------- whole database ----------------
def wipe_all():
    with get_engine().begin() as c:
        for t in PLAYER_TABLES + (events, players):
            c.execute(t.delete())


def export_zip():
    """All team data as CSV files in one zip, for research or backup. Player codes are left out."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        p = players_df()
        z.writestr("players.csv", p.drop(columns=["code"], errors="ignore").to_csv(index=False))
        for t in PLAYER_TABLES + (events,):
            z.writestr(f"{t.name}.csv", _df(sa.select(t)).to_csv(index=False))
    return buf.getvalue()
