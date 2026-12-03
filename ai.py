"""AI layer, shared by every team.

The AI has two jobs: (1) translate a player's free text note ("I stayed up all
night studying") into structured factors the rules engine understands, and
(2) phrase recommendations in a clear, encouraging voice. It never sets a
player's status. If no API key is configured, or a call fails, the app falls
back to keyword matching so it keeps working.
"""
import json
import os
import re

import team_profile

FACTOR_TYPES = [
    "sleep_loss", "academic_stress", "emotional_stress", "illness_symptoms", "injury_pain", "bone_pain",
    "possible_concussion", "medical_red_flag", "extra_physical_load", "travel", "nutrition", "menstrual_symptoms", "other",
]
DEFAULT_MODELS = ["claude-sonnet-5-5", "claude-sonnet-5"]

_client = None


def _get_key():
    key = os.environ.get("ANTHROPIC_API_KEY")
    try:
        import streamlit as st
        key = st.secrets.get("ANTHROPIC_API_KEY", key)
    except Exception:
        pass
    return key


def _models():
    try:
        import streamlit as st
        m = st.secrets.get("ANTHROPIC_MODEL")
        if m:
            return [m] + [x for x in DEFAULT_MODELS if x != m]
    except Exception:
        pass
    return DEFAULT_MODELS


def available():
    return bool(_get_key())


def _call(prompt, max_tokens=1500):
    """Call Claude, trying each model name in turn. Returns text or raises."""
    global _client
    import anthropic
    if _client is None:
        _client = anthropic.Anthropic(api_key=_get_key())
    last = None
    for model in _models():
        try:
            msg = _client.messages.create(model=model, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}])
            parts = [b.text for b in msg.content if getattr(b, "type", "") == "text"]
            text = "".join(parts).strip()
            if not text:  # some models spend the budget on a thinking block and return no text
                raise RuntimeError(f"The model returned no text (stop reason: {getattr(msg, 'stop_reason', 'unknown')})")
            return text
        except anthropic.NotFoundError as e:  # model name not available: try the next one
            last = e
            continue
    raise last or RuntimeError("No model available")


def _extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        if a != -1 and b > a:
            return json.loads(text[a:b + 1])
        raise


# ---------------- keyword fallback ----------------
_KEYWORDS = [
    (r"\b(all ?nighter|all night|no sleep|didn'?t sleep|did not sleep|up all night|stayed up|two hours of sleep|2 hours of sleep|barely slept|[1-4] hours of sleep)\b", "sleep_loss", 3, "Very little or no sleep"),
    (r"\b(couldn'?t sleep|bad sleep|slept badly|insomnia|woke up a lot|late night|up until [1-5])\b", "sleep_loss", 2, "Poor or short sleep"),
    (r"\b(exam|exams|test tomorrow|paper due|studying|midterm|midterms|finals|quiz)\b", "academic_stress", 2, "Heavy academic load"),
    (r"\b(stressed|overwhelmed|anxious|anxiety|homesick|upset|sad|down)\b", "emotional_stress", 2, "Feeling stressed or low"),
    (r"\b(fever|flu|sick|vomit|throwing up|sore throat|cold|chills|diarrhea)\b", "illness_symptoms", 2, "Illness symptoms"),
    (r"\b(hit my head|concussion|headache after|blurry|seeing stars|dizzy|took a ball to the head|ball to the face)\b", "possible_concussion", 2, "Possible concussion symptoms"),
    (r"\b(chest pain|fainted|passed out|can'?t breathe|heart racing)\b", "medical_red_flag", 3, "Possible medical red flag"),
    (r"\b(stress fracture|bone hurts|pain in my bone|(shin|shins|foot|feet|hip|heel)\b[^.]{0,40}\b(sore|pain|hurts|hurt|aches?|aching))\b", "bone_pain", 2, "Possible bone stress (localized shin, foot, or hip pain)"),
    (r"\b(skipped (breakfast|lunch|dinner|meals?)|didn'?t eat|haven'?t eaten|no time to eat)\b", "nutrition", 2, "Missed meals"),
    (r"\b(bus|flight|travel|got back late|returned late|got back at)\b", "travel", 2, "Travel or late return"),
    (r"\b(cramps|period)\b", "menstrual_symptoms", 1, "Menstrual symptoms"),
    (r"\b(pulled|strain|tweaked|twisted|rolled my ankle|sprain|hurts|pain|aches?|aching)\b", "injury_pain", 2, "Pain or a possible injury"),
]
_CRISIS = r"\b(kill myself|suicid|end my life|self ?harm|hurt myself|want to die|don'?t want to be here)\b"


def _keywords():
    """Team keywords from the profile come first, then the shared list."""
    extra = []
    try:
        for k in team_profile.get("keywords", []) or []:
            if k.get("type") in FACTOR_TYPES:
                extra.append((k["pattern"], k["type"], int(k.get("severity", 2)), k.get("summary", "")))
    except Exception:
        pass
    return extra + _KEYWORDS


def _fallback(note):
    t = (note or "").lower()
    factors, seen = [], set()
    for pat, typ, sev, summ in _keywords():
        if typ not in seen and re.search(pat, t):
            factors.append({"type": typ, "severity": sev, "summary": summ})
            seen.add(typ)
    safety = "crisis" if re.search(_CRISIS, t) else ("medical" if seen & {"medical_red_flag", "possible_concussion", "bone_pain"} else "none")
    return {"factors": factors, "safety": safety, "extra_load": None, "summary": "", "source": "keywords"}


# ---------------- note translation ----------------
NOTE_PROMPT = """You support the sports medicine and strength staff of {context} A player wrote this note with her daily check in:

<note>
{note}
</note>

Translate the note into structured factors for a training readiness rules engine. Return ONLY JSON with this shape:
{{
  "factors": [{{"type": one of {types}, "severity": 0 to 3, "summary": "6 to 12 plain words"}}],
  "safety": "none" | "medical" | "crisis",
  "extra_load": null or {{"activity": "short name", "minutes": integer, "rpe": integer 0 to 10}},
  "summary": "one plain sentence restating the note for the coach"
}}
Severity guide: 0 trivial, 1 mild, 2 clearly affects training today, 3 major (for example an all night study session, vomiting, or a hard three hour physical activity).
Use "medical" for possible concussion, chest pain, fainting, breathing problems, or localized bone pain. Use "crisis" only if the note suggests self harm or a mental health emergency.
Use "extra_load" only when the note describes {extra_hint} with enough detail to estimate minutes; estimate the RPE.
Do not add factors that the note does not support. If the note is empty or irrelevant, return no factors."""


def _context():
    return team_profile.get("life.ai_context", "a women's college sports team.").strip()


def interpret_note(note):
    note = (note or "").strip()
    if not note:
        return {"factors": [], "safety": "none", "extra_load": None, "summary": "", "source": "none"}
    fb = _fallback(note)
    if not available():
        return fb
    try:
        prompt = NOTE_PROMPT.format(context=_context(), note=note[:1500], types=json.dumps(FACTOR_TYPES),
                                    extra_hint=team_profile.get("life.extra_load_hint", "physical activity outside team sessions"))
        data = _extract_json(_call(prompt, max_tokens=2000))
        facs = []
        for f in data.get("factors", []) or []:
            if f.get("type") in FACTOR_TYPES:
                facs.append({"type": f["type"], "severity": max(0, min(3, int(f.get("severity", 1)))), "summary": str(f.get("summary", ""))[:120]})
        safety = data.get("safety") if data.get("safety") in ("none", "medical", "crisis") else "none"
        # Never let the AI downgrade a keyword crisis or medical flag
        if fb["safety"] == "crisis" or (fb["safety"] == "medical" and safety == "none"):
            safety = fb["safety"]
        extra = data.get("extra_load")
        if extra and not (isinstance(extra, dict) and str(extra.get("minutes", "")).isdigit()):
            extra = None
        return {"factors": facs, "safety": safety, "extra_load": extra, "summary": str(data.get("summary", ""))[:300], "source": "ai"}
    except Exception as e:
        fb["error"] = type(e).__name__
        return fb


# ---------------- player message ----------------
MSG_PROMPT = """You are the voice of {app}, a daily readiness app for a player on {context} Write a short, warm, direct message to her (2 to 3 sentences, under 70 words) that explains today's guidance. Speak to her as "you". Do not add any new training advice beyond what is listed, do not diagnose anything, and do not use dashes.

Status: {status}
Headline: {headline}
Today's session focus: {today}
Adjustments: {adjust}
Recovery: {recover}
What she wrote: {note}"""


def player_message(status, out, note):
    if not available():
        return None
    try:
        return _call(MSG_PROMPT.format(app=team_profile.get("app.name", "the app"), context=_context(), status=status, headline=out["headline"], today=out["today"],
                                       adjust="; ".join(out["adjust"]) or "none", recover="; ".join(out["recover"]) or "none",
                                       note=(note or "nothing")[:600]), max_tokens=1200)
    except Exception:
        return None


# ---------------- staff brief ----------------
BRIEF_PROMPT = """You support the coaching staff of {context} Today is {md}. Here is today's readiness summary (one line per player):

{rows}

Staff notes for today, written by the coaches (treat them as reliable context and fold them in where relevant):
{notes}

Write a staff brief of at most 180 words with three short parts: (1) who needs the athletic trainer before training, (2) who needs a modified load and why, (3) anything the head coach should know (missing check ins, {outside} load, {sport_hint}, and how the staff notes affect today). Use plain sentences, no dashes, and do not invent information."""


def staff_brief(md, rows_text, staff_notes=""):
    if not available():
        return None
    try:
        sport = team_profile.sport()
        prompt = BRIEF_PROMPT.format(context=_context(), md=md, rows=rows_text[:6000], notes=(staff_notes or "none")[:2000],
                                     outside=team_profile.get("life.outside_load_kind", "outside activity").lower(),
                                     sport_hint=sport.AI_SPORT_HINT)
        return _call(prompt, max_tokens=2000)
    except Exception as e:
        return f"The staff brief could not be generated right now ({type(e).__name__})."
