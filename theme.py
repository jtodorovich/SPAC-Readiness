"""Look and feel. Colors, names, and the header badge come from the team profile, so every
school's app carries its own identity while sharing the same layout. Phone friendly."""
import html

import streamlit as st

import team_profile

INK = "#1F2933"
MUTED = "#5B6770"
STATUS_COLORS = {"GREEN": ("#E5F4E4", "#1E6B2A"), "AMBER": ("#FDF1DC", "#8A5200"), "RED": ("#F8E8EA", "#A6192E"),
                 "NO CHECK IN": ("#EEF0F3", "#5B6770")}
STATUS_WORDS = {"GREEN": "Train as planned", "AMBER": "Modify today", "RED": "See the athletic trainer first",
                "NO CHECK IN": "No check in yet"}


def colors():
    c = dict(team_profile.get("colors", {}))
    c.setdefault("stripe", [c["accent"], c["highlight"], "#FFFFFF"])
    c.setdefault("badge_bg", c["highlight"])
    c.setdefault("badge_fg", c["primary"])
    return c


def color_for(kind_key):
    """Sport chart colors can name a profile color ('primary') or give a hex value."""
    c = colors()
    return c.get(kind_key, kind_key) if isinstance(kind_key, str) else kind_key


def inject():
    c = colors()
    P, A, H = c["primary"], c["accent"], c["highlight"]
    st.markdown(f"""
<style>
  .block-container {{ max-width: 1320px; padding-top: 3.4rem; padding-bottom: 3rem; }}
  #MainMenu, footer {{ visibility: hidden; }}
  h1, h2, h3, h4 {{ color: {P}; }}
  .rd-hero {{ background: {P}; color: white; border-radius: 14px; padding: 0 0 16px 0; margin-bottom: 14px; overflow: hidden; }}
  .rd-stripe {{ display: flex; height: 7px; margin-bottom: 14px; }}
  .rd-stripe span {{ flex: 1; }}
  .rd-hero .in {{ padding: 0 20px; }}
  .rd-badge {{ display: inline-block; background: {c['badge_bg']}; color: {c['badge_fg']}; font-size: 11.5px; font-weight: 800;
               letter-spacing: 1.6px; padding: 3px 10px; border-radius: 6px; margin-bottom: 8px; }}
  .rd-hero .k {{ color: #DCE3EC; font-size: 12px; letter-spacing: 2px; font-weight: 700; }}
  .rd-hero .t {{ font-size: 26px; font-weight: 800; line-height: 1.15; margin-top: 2px; color: #FFFFFF; }}
  .rd-hero .s {{ color: #DCE3EC; font-size: 14px; margin-top: 4px; }}
  .rd-hero .by {{ color: #B9C4D2; font-size: 12px; margin-top: 8px; }}
  .rd-chip {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12.5px; font-weight: 700; margin-right: 6px; }}
  .rd-status {{ border-radius: 14px; padding: 16px 18px; margin: 6px 0 12px 0; border-left: 8px solid; }}
  .rd-status, .rd-status * {{ color: {INK} !important; }}
  .rd-status .h {{ font-size: 21px; font-weight: 800; }}
  .rd-status .b {{ font-size: 15px; margin-top: 4px; }}
  .rd-status .who {{ font-weight: 800; }}
  .rd-card {{ background: #F5F7FA; border-radius: 12px; padding: 12px 16px; margin: 8px 0; }}
  .rd-card, .rd-card li {{ color: {INK} !important; }}
  .rd-card .ct {{ color: {A} !important; font-weight: 800; font-size: 13px; letter-spacing: 1px; text-transform: uppercase; margin-bottom: 4px; }}
  .rd-card ul {{ margin: 4px 0 0 18px; padding: 0; }}
  .rd-card li {{ margin-bottom: 4px; }}
  .rd-tile {{ background: #F5F7FA; border-radius: 12px; padding: 10px 12px; text-align: center; border-top: 4px solid {P}; }}
  .rd-tile .v {{ font-size: 28px; font-weight: 800; }}
  .rd-tile .l {{ font-size: 12.5px; color: {MUTED} !important; }}
  .rd-pilot {{ background: #FBF3E0; border: 1px solid #C69214; color: #6B4E00 !important; border-radius: 10px; padding: 8px 12px;
               font-size: 13.5px; margin-bottom: 10px; }}
  .rd-pilot * {{ color: #6B4E00 !important; }}
  div.stButton > button, div.stFormSubmitButton > button, div.stDownloadButton > button {{ border-radius: 10px; font-weight: 700; min-height: 44px; }}
  div.stFormSubmitButton > button {{ background: {P}; color: white; border: none; }}
  div.stFormSubmitButton > button:hover {{ background: {A}; color: white; }}
  @media (max-width: 640px) {{
    .block-container {{ padding-left: 0.8rem; padding-right: 0.8rem; padding-top: 3rem; }}
    .rd-hero .t {{ font-size: 22px; }}
    .rd-tile .v {{ font-size: 22px; }}
    .rd-tile {{ padding: 6px 6px; }}
  }}
</style>""", unsafe_allow_html=True)


def hero(kicker, title, sub="", byline=True):
    e = html.escape
    c = colors()
    stripe = "".join(f'<span style="background:{s}"></span>' for s in c["stripe"])
    badge = team_profile.get("team.badge") or f"{team_profile.get('team.short')} {team_profile.get('team.team')}".upper()
    by = (f'<div class="by">Built for {e(team_profile.get("team.short"))} {e(team_profile.get("team.team"))} by the '
          f'{e(team_profile.get("team.built_by"))}</div>') if byline else ""
    st.markdown(f'<div class="rd-hero"><div class="rd-stripe">{stripe}</div><div class="in">'
                f'<div class="rd-badge">{e(badge)}</div><div class="k">{e(kicker)}</div><div class="t">{e(title)}</div>'
                f'<div class="s">{e(sub)}</div>{by}</div></div>', unsafe_allow_html=True)


def chip(text, status=None, bg=None, fg=None):
    if status:
        bg, fg = STATUS_COLORS.get(status, STATUS_COLORS["NO CHECK IN"])
    return f'<span class="rd-chip" style="background:{bg or "#EEF0F3"};color:{fg or INK}">{html.escape(str(text))}</span>'


def status_box(status, headline, body=""):
    bg, fg = STATUS_COLORS.get(status, STATUS_COLORS["NO CHECK IN"])
    st.markdown(f'<div class="rd-status" style="background:{bg};border-color:{fg}"><div class="h" style="color:{fg} !important">'
                f'{STATUS_WORDS.get(status, status)}</div><div class="b">{html.escape(headline)}</div>'
                + (f'<div class="b">{html.escape(body)}</div>' if body else "") + '</div>', unsafe_allow_html=True)


def attention_card(status, name, detail, reasons, note):
    bg, fg = STATUS_COLORS[status]
    e = html.escape
    note_html = f" Her note: “{e(note)}”" if note else ""
    st.markdown(f'<div class="rd-status" style="background:{bg};border-color:{fg};padding:10px 14px"><div class="b">'
                f'<span class="who" style="color:{fg} !important">{e(name)}</span> ({e(detail)}): {STATUS_WORDS[status]}. '
                f'{e(reasons)}.{note_html}</div></div>', unsafe_allow_html=True)


def card(title, items):
    items = [i for i in (items or []) if i]
    if not items:
        return
    lis = "".join(f"<li>{html.escape(str(i))}</li>" for i in items)
    st.markdown(f'<div class="rd-card"><div class="ct">{html.escape(title)}</div><ul>{lis}</ul></div>', unsafe_allow_html=True)


def tiles_row(items):
    """items: list of (value, label, color). Renders as a wrapping row that stays compact on phones."""
    cells = "".join(f'<div class="rd-tile" style="border-top-color:{c};flex:1 1 90px;min-width:88px">'
                    f'<div class="v" style="color:{c} !important">{html.escape(str(v))}</div><div class="l">{html.escape(l)}</div></div>'
                    for v, l, c in items)
    st.markdown(f'<div style="display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 10px 0">{cells}</div>', unsafe_allow_html=True)


def pilot_banner():
    school = html.escape(team_profile.get("team.short", "the school"))
    st.markdown(f'<div class="rd-pilot"><b>Pilot mode.</b> This version holds demo data. Do not enter real player information '
                f'until {school} has approved how the data is stored and who can see it.</div>', unsafe_allow_html=True)
