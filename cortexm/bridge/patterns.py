"""The μ=0 extraction pattern library.

High-precision syntactic patterns over Subject-Relation-Value triples:
first-person (user), third-person (entities), and assistant-turn
(second-person) forms, with temporal anchors resolved by bridge.dates.
Zero LLM calls — this is the deterministic perception layer that makes
BEAM-honest μ=0 ingest possible while competitors burn LLM extraction
at write time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from cortexm.bridge.dates import find_dates

# ---------------------------------------------------------------- helpers

# Case-sensitive (scoped — patterns compile with re.I for verbs, but
# entity values must keep their capitalization semantics): first word
# capitalized, subsequent words capitalized or internal to the name.
ORG = r"(?-i:[A-Z][\w&'.,-]*)(?:\s+(?-i:[A-Z])[\w&'.,-]*)*"
NAME = r"(?-i:[A-Z][a-zA-Z'-]+)(?:\s+(?-i:[A-Z])[a-zA-Z'-]+)?"
LOWERPH = r"[a-zA-Z][\w' +#.-]{1,44}"

PRONOUNS = {"she", "he", "they", "it", "her", "him", "them"}
FIRST_PRONOUNS = {"i", "we", "me", "us", "my", "our"}

ROLE_BLOCK = {
    "tired", "happy", "sad", "sorry", "sure", "okay", "ok", "fine",
    "glad", "ready", "here", "back", "busy", "excited", "curious",
    "confused", "hungry", "free", "done", "good", "great", "well",
    "not", "just", "still", "new", "all", "so", "very", "really",
}

FAMILY_MAP = {
    "sister": "sibling", "brother": "sibling", "twin": "sibling",
    "mother": "parent", "mom": "parent", "father": "parent", "dad": "parent",
    "wife": "spouse", "husband": "spouse", "partner": "spouse",
    "daughter": "child", "son": "child", "cousin": "friend",
}

IS_MY_MAP = {
    "sister": "sibling", "brother": "sibling", "mother": "parent",
    "mom": "parent", "father": "parent", "dad": "parent", "wife": "spouse",
    "husband": "spouse", "partner": "spouse", "friend": "friend",
    "colleague": "friend", "teammate": "friend", "cousin": "friend",
    "manager": "reports_to", "boss": "reports_to",
}


@dataclass
class Candidate:
    subject: str
    relation: str
    value: str
    confidence: float
    pattern: str
    span: tuple[int, int] = (0, 0)
    valid_from: str | None = None
    valid_to: str | None = None
    retraction: bool = False
    note: str = ""
    # Tier-4 fix: track whether this candidate came from a strict
    # trigger match or a Bitap-widened trigger. Bitap widening is
    # essential for OOD recall (catches "wrks" -> "works"), but the
    # wider net admits false positives — a sentence that triggered
    # on a fuzzy match should carry a slightly lower confidence so
    # the writer's min_confidence threshold can filter out noisy
    # extractions. Stays μ=0 — the flag is deterministic.
    trigger_source: str = "strict"  # "strict" | "bitap_widened"


@dataclass
class ExtractionContext:
    user_id: str = "default"
    agent_id: str | None = None
    run_id: str | None = None
    ts: datetime | None = None
    speaker: str = "user"          # user | assistant | system
    subject_name: str | None = None  # learned canonical name of the user
    lexicon: set[str] = field(default_factory=set)

    @property
    def subject(self) -> str:
        return self.subject_name or f"user:{self.user_id}"


def clean_value(v: str) -> str:
    v = v.strip().strip('"\',.!?;:')
    v = re.sub(r"^(?:the|a|an)\s+", "", v, flags=re.I)
    v = re.sub(r"\s+", " ", v)
    v = v.strip().rstrip(".,!?;:")
    return v.strip()


def date_in(text: str, ts: datetime | None) -> str | None:
    if ts is None:
        return None
    ds = find_dates(text, ts)
    return ds[0]["iso"] if ds else None


# ---------------------------------------------------------------- patterns
# Each entry: (name, regex, handler(match, ctx, sent_span) -> list[Candidate])
# m.group("val") etc. Handlers return candidates with subject placeholder
# "SELF" resolved by the extractor to ctx.subject.

PATTERNS: list[tuple[str, re.Pattern, object]] = []


def pattern(name: str, rx: str):
    compiled = re.compile(rx, re.I | re.M)

    def deco(fn):
        PATTERNS.append((name, compiled, fn))
        return fn

    return deco


# --- identity -------------------------------------------------------------
@pattern("name_intro", rf"\bmy name is\s+(?P<val>{NAME})")
def _name(m, ctx, sp, ts, sent):
    full = clean_value(m.group("val"))
    out = []
    if ctx.subject_name is None or ctx.subject_name.lower() != full.lower():
        out.append(Candidate("SELF", "name", full, 0.95, "name_intro", (sp[0] + m.start(), sp[0] + m.end())))
    parts = full.split()
    if len(parts) > 1 and len(parts[0]) > 2:
        out.append(Candidate(full, "alias", parts[0], 0.9, "name_intro_alias"))
    return out


@pattern("called", rf"\b(?:i am called|i'm called|call me|i go by|you can call me|going by)\s+(?P<val>{NAME})")
def _called(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    rel = "name" if ctx.subject_name is None else "alias"
    target = ctx.subject_name or "SELF"
    return [Candidate(target, rel, v, 0.9, "called")]


_NAME_STOP = ROLE_BLOCK | {"a","an","the","from","in","at","on","to","for","and","but","so","just","not","really","very","here","there","back","home","work","working","based","living","moving","done","fine","good","bad","ok","okay"}


@pattern("name_informal", r"\b(?:hey\s+)?(?:i[' ]?m|im|i am)\s+(?P<val>[a-z]{2,20}(?:\s+[a-z]{2,20}){1,2})(?=[\s,.!?]|$)")
def _name_informal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    words = v.lower().split()
    if len(words) < 2 or len(words) > 3:
        return []
    if any(w in _NAME_STOP for w in words):
        return []
    vt = " ".join(w.capitalize() for w in words)
    return [Candidate("SELF", "name", vt, 0.65, "name_informal")]


@pattern("name_es", r"\b(?:mi nombre es|mi nombre is|me llamo|soy)\s+(?P<val>[A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+){0,2})")
def _name_es(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in ROLE_BLOCK:
        return []
    return [Candidate("SELF", "name", v, 0.9, "name_es")]


# --- employment ------------------------------------------------------------
WORK_AT = rf"(?P<val>{ORG})"
@pattern("works_at",
         rf"\bi(?:'?m)?\s+(?:(?:now|currently|these days)\s+)?"
         rf"(?:work|worked|working"
         rf"|am\s+(?:(?:now|currently|these days)\s+)?working"
         rf"|now\s+work)\s+(?:at|for)\s+(?:the\s+)?{WORK_AT}")
def _works(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    vf = date_in(sent, ts) if re.search(r"\b(joined|started|got a job)\b", sent, re.I) else None
    return [Candidate("SELF", "works_at", v, 0.92, "works_at", valid_from=vf)]


@pattern("joined_org",
         rf"\bi\s+(?:(?:just|finally|recently|recently\s+just)?\s+)?"
         rf"(?:joined|started(?:\s+working)?\s+at|got a job at|moved to a job at"
         rf"|(?:took|accepted|landed)\s+an?\s+(?:position|job|role|offer)\s+at"
         rf"|signed\s+with|moved on to|ended up at)\s+{WORK_AT}")
@pattern("joined_org_contracted",
         rf"\bi(?:'ve| have)\s+(?:moved on to|ended up at|joined|started at)\s+{WORK_AT}")
def _joined(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "works_at", v, 0.92, "joined_org",
                      valid_from=date_in(sent, ts))]


@pattern("now_at_org",
         rf"\b(?:i'?m\s+(?:currently\s+)?(?:finding my stride|settling in|starting out|diving into\s+\w+(?:\s+\w+){{0,2}}|doing\s+\w+(?:\s+\w+){{0,2}})\s+at"
         rf"|my new\s+(?:job|role|gig|position)\s+is\s+at"
         rf"|i'?ve\s+(?:landed|ended up)\s+at)\s+{WORK_AT}")
def _now_at_org(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "works_at", v, 0.9, "now_at_org",
                      valid_from=date_in(sent, ts))]


@pattern("at_org", rf"\bi'?m\s+(?:now\s+|currently\s+|these days\s+)?at\s+(?P<val>{ORG})")
def _at_org(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "works_at", v, 0.85, "at_org")]


@pattern("works_at_informal", r"\b(?:i\s+)?(?:work|working|worked)\s+(?:at|for)\s+(?P<val>[a-z][a-z0-9&'.-]*(?:\s+[a-z0-9&'.-]+){0,3}?)(?=\s+as\b|\s+como\b|[,.!?]|$)")
def _works_informal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if len(v) < 2 or v.lower() in _LOC_STOP or v.lower() in {"a", "the", "home", "school"}:
        return []
    return [Candidate("SELF", "works_at", v.title() if v.islower() else v, 0.6, "works_at_informal")]


@pattern("role_informal_after_org", r"\b(?:work|working|worked)\s+(?:at|for)\s+[a-z][a-z0-9&'.-]*(?:\s+[a-z0-9&'.-]+){0,3}?\s+(?:as|como)\s+(?:an?\s+)?(?P<val>[a-z][a-z /-]{2,40}?)(?=[,.!?]|$)")
def _role_informal_after_org(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if len(v) < 2:
        return []
    return [Candidate("SELF", "role", v, 0.6, "role_informal_after_org")]


@pattern("works_at_es", r"\b(?:trabajo|trabajé|trabajaba|estoy trabajando)\s+(?:como\s+(?P<role>[a-záéíóúñ /-]{2,40}?)\s+)?(?:en|para)\s+(?P<val>[A-Za-z][A-Za-z0-9&'.-]*(?:\s+[A-Za-z0-9&'.-]+){0,2}?)(?=\s+desde\b|\s+from\b|[,.!?]|$)")
def _works_at_es(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    out = [Candidate("SELF", "works_at", v, 0.85, "works_at_es")]
    role = clean_value(m.group("role") or "")
    if role:
        out.append(Candidate("SELF", "role", role, 0.75, "works_at_es_role"))
    vf = date_in(sent, ts)
    if vf:
        out[0] = Candidate("SELF", "works_at", v, 0.85, "works_at_es", valid_from=vf)
    return out


@pattern("left_org",
         rf"\bi\s+(?:left|quit|resigned from|was laid off from|departed)\s+(?P<val>{ORG})")
def _left(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    vf = date_in(sent, ts)
    return [Candidate("SELF", "left", v, 0.9, "left_org", valid_from=vf,
                      retraction=True)]


@pattern("wrapped_up_at",
         rf"\b(?:wrapping up|wrapped up|finished up|done|moving on from|stepped away from|parted ways with)\s+(?:at|with|from)?\s*(?P<val>{ORG})")
def _wrapped_up(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    vf = date_in(sent, ts)
    return [Candidate("SELF", "left", v, 0.85, "wrapped_up_at", valid_from=vf,
                      retraction=True)]


@pattern("no_longer", rf"\bi\s+(?:no longer|don'?t|do not)\s+work\s+(?:at|for)\s+(?P<val>{ORG})")
def _no_longer(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "left", v, 0.88, "no_longer", retraction=True)]


@pattern("no_longer_at", rf"\bi'?m\s+no longer\s+(?:at|with)\s+(?P<val>{ORG})")
def _no_longer_at(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "left", v, 0.88, "no_longer_at", retraction=True)]


@pattern("role", rf"\bi\s+work\s+as\s+(?:a|an|the)\s+(?P<val>[a-zA-Z][a-zA-Z /-]{{2,40}}?)(?=[,.!?]|\s+(?:at|in|on|with|for|and|but|where)\b|$)"
              rf"|\bi'?m\s+(?:a|an|the)\s+(?P<val2>[a-zA-Z][a-zA-Z /-]{{2,40}}?)(?=[,.!?]|\s+(?:at|in|on|with|for|and|but|where)\b|$)"
              rf"|\bi\s+am\s+(?:a|an|the)\s+(?P<val3>[a-zA-Z][a-zA-Z /-]{{2,40}}?)(?=[,.!?]|\s+(?:at|in|on|with|for|and|but|where)\b|$)")
def _role(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or m.group("val3"))
    if v.lower() in ROLE_BLOCK:
        return []
    return [Candidate("SELF", "role", v, 0.85, "role")]


@pattern("role_as", rf"\bas\s+(?:a|an)\s+(?P<val>[a-z][a-z /-]{{2,40}}?)(?=[,.!?]|\s+(?:at|in|on|with|for)\b|$)")
def _role_as(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in ROLE_BLOCK:
        return []
    return [Candidate("SELF", "role", v, 0.8, "role_as")]


@pattern("role_my", rf"\bmy\s+(?:job|role|title|position)\s+is\s+(?:a|an|the)?\s*(?P<val>[a-z][a-z /-]{{2,40}}?)(?=[,.!?]|\s+(?:at|in|on|with|for)\b|$)")
def _role_my(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "role", v, 0.9, "role_my")]


@pattern("reports_to", rf"\bmy\s+(?:manager|boss|lead|supervisor|team lead)\s+is\s+(?P<val>{NAME})")
def _mgr(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "reports_to", clean_value(m.group("val")), 0.9, "reports_to")]


@pattern("i_report", rf"\bi\s+report\s+to\s+(?P<val>{NAME})")
def _i_report(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "reports_to", clean_value(m.group("val")), 0.9, "i_report")]


@pattern("member_of", rf"\bi'?m\s+(?:now\s+)?(?:on|part of)\s+the\s+(?P<val>[A-Z][\w-]*(?:\s+[\w-]+)*?)\s*(?:team|group|squad|org)?\b")
def _member(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if not v:
        return []
    team = v if v.lower().endswith(("team", "group", "squad")) else f"{v} team"
    return [Candidate("SELF", "member_of", team, 0.88, "member_of")]


@pattern("joined_team", rf"\bi\s+joined\s+the\s+(?P<val>[A-Z][\w-]*(?:\s+[\w-]+)*?)\s+(?:team|group|squad)\b")
def _joined_team(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "member_of", f"{v} team", 0.9, "joined_team",
                      valid_from=date_in(sent, ts))]


# --- residence -------------------------------------------------------------
@pattern("lives_in", rf"\bi\s+(?:live|lived|'m living|am living|'m based|am based|reside|am stationed|settled)\s+in\s+(?P<val>{ORG})")
def _lives(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "lives_in", clean_value(m.group("val")), 0.92, "lives_in")]


@pattern("based_out_of", rf"\bi'?m\s+based out of\s+(?P<val>{ORG})")
def _based_out_of(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "lives_in", clean_value(m.group("val")), 0.9, "based_out_of")]


@pattern("home_base", rf"\b(?:(?P<val>[A-Z][A-Za-z.-]*(?:\s+[A-Z][A-Za-z.-]*){{0,3}})(?:'s been|'s| has been| is)\s+my home base|my home base is\s+(?:in\s+)?(?P<val2>{ORG}))\b")
def _home_base(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", "lives_in", v, 0.9, "home_base")]


_LOC_STOP = {"fact","love","trouble","debt","charge","bed","school","town","here","there","general","theory","practice","pain","shape","time","business","touch","control","order","line","front","back","return","progress","place","motion","effect","turn","common","private","public","total","full","part","prison","hospital","therapy","recovery","hiding","danger","doubt","limbo","transit","hell","heaven","space","awe","shock","mind","sync","bloom","rut","flux","play","tears","debt"}


@pattern("im_in", rf"\bi'?m\s+(?:currently\s+|now\s+)?in\s+(?P<val>{ORG})")
def _im_in(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in ("fact", "love", "trouble", "debt", "charge", "love with"):
        return []
    return [Candidate("SELF", "lives_in", v, 0.7, "im_in")]


@pattern("lives_in_informal", r"\b(?:i\s+(?:live|reside|am based)\s+in|i'?m\s+based\s+in)\s+(?P<val>[a-z][a-z]{2,24})(?=[\s,.!?]|$)")
def _lives_in_informal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in _LOC_STOP:
        return []
    return [Candidate("SELF", "lives_in", v.title(), 0.6, "lives_in_informal")]


@pattern("lives_in_es", r"\b(?:vivo en|vivo actualmente en|estoy viviendo en|me mudé a|me mude a)\s+(?P<val>[A-Za-zÁÉÍÓÚÑáéíóúñ][A-Za-zÁÉÍÓÚÑáéíóúñ .'-]{1,40}?)(?=\s+y\b|[,.!?]|$)")
def _lives_in_es(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    rel = "moved_to" if "mud" in m.group(0).lower() else "lives_in"
    vf = date_in(sent, ts) if rel == "moved_to" else None
    return [Candidate("SELF", rel, v, 0.85, "lives_in_es", valid_from=vf)]


@pattern("lives_in_bare_informal", r"^(?:live|living|based)\s+in\s+(?P<val>[a-z][a-z]{2,24})(?=[\s,.!?]|$)")
def _lives_in_bare_informal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in _LOC_STOP:
        return []
    return [Candidate("SELF", "lives_in", v.title(), 0.55, "lives_in_bare_informal")]


@pattern("moved_to_informal", r"\b(?:i|we)\s+(?:moved|relocated)\s+to\s+(?P<val>[a-z][a-z]{2,24})(?=[\s,.!?]|$)")
def _moved_to_informal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in _LOC_STOP:
        return []
    vf = date_in(sent, ts)
    return [Candidate("SELF", "moved_to", v.title(), 0.75, "moved_to_informal", valid_from=vf)]


@pattern("moved_from_to", rf"\b(?:i|we)\s+(?:moved|relocated)\s+from\s+(?P<origin>{ORG})\s+to\s+(?P<val>{ORG})")
def _moved_from_to(m, ctx, sp, ts, sent):
    origin = clean_value(m.group("origin"))
    dest = clean_value(m.group("val"))
    vf = date_in(sent, ts)
    return [Candidate("SELF", "moved_to", dest, 0.94, "moved_from_to", valid_from=vf),
            Candidate("SELF", "lives_in", origin, 0.75, "moved_from_to_origin", valid_to=vf)]


@pattern("moved_to", rf"\b(?:i|we)\s+(?:moved|relocated|made the move|ended up moving)\s+to\s+(?P<val>{ORG})")
def _moved(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "moved_to", v, 0.92, "moved_to",
                      valid_from=date_in(sent, ts))]


# --- preferences -----------------------------------------------------------
LIKE_TAIL = r"(?=[,.!?]|\s+(?:but|though|when|because|and|so|especially)\b|$)"
@pattern("likes", rf"\bi\s+(?:(?:really|absolutely|totally)\s+)?(?:love|loved|like|liked|enjoy|enjoyed)\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?){LIKE_TAIL}")
def _likes(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in ("it", "that", "this", "them", "you"):
        return []
    return [Candidate("SELF", "likes", v, 0.85, "likes")]


@pattern("fan_of", rf"\bi'?m\s+(?:a|an)\s+(?:big\s+)?fan\s+of\s+(?P<val>{LOWERPH})")
def _fan(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "likes", clean_value(m.group("val")), 0.85, "fan_of")]


@pattern("favorite", rf"\bmy favorite\s+[\w ]{{2,24}}\s+is\s+(?P<val>{LOWERPH})")
def _favorite(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "likes", clean_value(m.group("val")), 0.88, "favorite")]


@pattern("dislikes", rf"\bi\s+(?:hate|hated|dislike|can'?t stand|don'?t like|do not like)\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?){LIKE_TAIL}")
def _dislikes(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "dislikes", clean_value(m.group("val")), 0.85, "dislikes")]


@pattern("prefers", rf"\bi\s+(?:'d\s+)?(?:prefer|preferre?d)\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?:\s+(?:over|to|than)\s+[\w' -]+)?{LIKE_TAIL}")
def _prefers(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    cat = re.search(r"\bfor\s+([a-z][a-z ]{2,20})", sent[m.start():])
    if cat:
        v = f"{v} (for {clean_value(cat.group(1))})"
    return [Candidate("SELF", "prefers", v, 0.9, "prefers")]


@pattern("pref_change", rf"\b(?:actually|these days|nowadays|lately|recently)[,.]?\s*(?:i\s+)?(?:prefer|like|love|drink|use|order)\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?=[,.!?]|$|\s+(?:but|though|and)\b)")
def _pref_change(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.88, "pref_change")]


@pattern("switched_to", rf"\b(?:i'?ve|i have|i)\s+switched\s+to\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?=[,.!?]|$|\s+(?:but|though|and)\b)")
def _switched(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.88, "switched_to")]


@pattern("switched_from_to", rf"\b(?:switched|shifted|changed)\s+from\s+[a-zA-Z][\w' +#.-]{{1,44}}?\s+to\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?=[,.!?]|$|\s+(?:but|though|and|for)\b)")
def _switched_from_to(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.86, "switched_from_to")]


@pattern("committed_to_pref", rf"\b(?:fully\s+)?(?:committed to|settled on|sticking with|gone with|going with)\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?=[,.!?]|$|\s+(?:but|though|and|for|now)\b)")
def _committed_pref(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.82, "committed_to_pref")]


@pattern("ditched_for", rf"\b(?:i\s+)?ditched\s+[a-zA-Z][\w' +#.-]{{1,44}}?\s+for\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?=[,.!?]|$|\s+(?:but|though|and|for)\b)")
def _ditched_for(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.84, "ditched_for")]


@pattern("replaced_with", rf"\b[a-zA-Z][\w' +#.-]{{1,44}}?\s+(?:has been|was|is|'s been)?\s*replaced\s+(?:with|by)\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)(?=[,.!?]|$|\s+(?:but|though|and|for|now)\b)")
def _replaced_with(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.82, "replaced_with")]


@pattern("more_of_a", rf"\bi'?m\s+more\s+of\s+a\s+(?P<val>{LOWERPH})\s+(?:person|guy|girl|fan|drinker|person\s+now)")
def _more_of(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "prefers", clean_value(m.group("val")), 0.82, "more_of_a")]


# --- skills & education ----------------------------------------------------
@pattern("skill_know", rf"\bi\s+(?:know|code in|write|program in|build with)\s+(?P<val>[A-Za-z+#.][\w+#.]*(?:\s+(?:and|&)\s+[A-Za-z+#.][\w+#.]*)*)")
def _skill(m, ctx, sp, ts, sent):
    out = []
    for part in re.split(r"\s+(?:and|&)\s+", clean_value(m.group("val"))):
        if len(part) > 1 and part.lower() not in ("it", "that", "this", "them"):
            out.append(Candidate("SELF", "has_skill", part, 0.85, "skill_know"))
    return out


@pattern("skill_learning", rf"\bi(?:'ve|\s+have)\s+been\s+learning\s+(?P<val>[A-Za-z+#.][\w+#.]*)|\bi'?m\s+learning\s+(?P<val2>[A-Za-z+#.][\w+#.]*)")
def _skill_learn(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", "has_skill", v, 0.8, "skill_learning")] if v else []


@pattern("skill_prof", rf"\bi(?:'?m|\s+am)\s+(?:proficient|skilled|experienced)\s+(?:in|at)\s+(?P<val>[\w+#. ]{{2,40}})")
def _skill_prof(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "has_skill", clean_value(m.group("val")), 0.85, "skill_prof")]


@pattern("skill_have", rf"\bi\s+have\s+(?:a\s+)?skills?\s+(?:in|with)\s+(?P<val>[A-Za-z+#.][\w+#.]*(?:\s+(?:and|&)\s+[A-Za-z+#.][\w+#.]*)*)")
def _skill_have(m, ctx, sp, ts, sent):
    # "I have skill in rust" / "I have skills with python and go".
    # The in/with preposition is load-bearing: without it, "I have
    # skill issues" would misfire — same shape as skill_know above.
    out = []
    for part in re.split(r"\s+(?:and|&)\s+", clean_value(m.group("val"))):
        if len(part) > 1 and part.lower() not in ("it", "that", "this", "them"):
            out.append(Candidate("SELF", "has_skill", part, 0.85, "skill_have"))
    return out


@pattern("skill_comfortable", rf"\bi'?m\s+(?:comfortable|familiar|experienced|hands-on)\s+with\s+(?P<val>[A-Za-z+#.][\w+#.]*(?:\s*(?:,\s*(?:and\s+)?|\band\b|&\s*)\s*[A-Za-z+#.][\w+#.]*)*)")
def _skill_comfortable(m, ctx, sp, ts, sent):
    out = []
    for part in re.split(r"\s*(?:,\s*(?:and\s+)?|\band\b|&)\s*", clean_value(m.group("val"))):
        part = part.strip().strip(',').strip()
        if len(part) > 1 and part.lower() not in ("it", "that", "this", "them"):
            out.append(Candidate("SELF", "has_skill", part, 0.82, "skill_comfortable"))
    return out


@pattern("skill_mine", rf"\bmy\s+skills?\s+(?:include|includes|are|:)\s*(?P<val>[A-Za-z+#.][\w+#.]*)(?=[.!?]|$)")
def _skill_mine(m, ctx, sp, ts, sent):
    # "My skills include welding." The end-anchor lookahead keeps
    # multi-word tails ("paying bills on time") from matching.
    v = clean_value(m.group("val") or "")
    return [Candidate("SELF", "has_skill", v, 0.82, "skill_mine")] if v else []


@pattern("studied_at", rf"\bi\s+studied\s+(?P<major>[a-z][a-z ]{{2,40}}?)\s+at\s+(?P<val>{ORG})")
def _studied(m, ctx, sp, ts, sent):
    major = clean_value(m.group("major"))
    org = clean_value(m.group("val"))
    return [Candidate("SELF", "studied", f"{major} at {org}", 0.88, "studied_at")]


@pattern("majored", rf"\bi\s+majored\s+in\s+(?P<val>[a-z][a-z ]{{2,40}})|\bmy degree is in\s+(?P<val2>[a-z][a-z ]{{2,40}})")
def _majored(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", "studied", v, 0.85, "majored")] if v else []


@pattern("speaks", rf"\bi\s+speak\s+(?P<val>[A-Za-z]+(?:\s+and\s+[A-Za-z]+)*)")
def _speaks(m, ctx, sp, ts, sent):
    out = []
    for part in re.split(r"\s+and\s+", clean_value(m.group("val"))):
        out.append(Candidate("SELF", "speaks", part, 0.85, "speaks"))
    return out


# --- personal ---------------------------------------------------------------
@pattern("birthday", rf"\b(?:my birthday|my bday)\s+(?:is|lands on|falls on)\s+(?P<val>[^,.!?]{{3,30}})|\bi was born on\s+(?P<val2>[^,.!?]{{3,30}})")
def _birthday(m, ctx, sp, ts, sent):
    raw = m.group("val") or m.group("val2") or ""
    v = clean_value(raw)
    return [Candidate("SELF", "birthday", v, 0.9, "birthday")]


@pattern("birthday_informal", r"\b(?:bday|birthday)\s*(?:is\s*|:)?\s*(?P<val>[a-zA-Z]{3,12}\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?)")
def _birthday_informal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if len(v) < 4:
        return []
    return [Candidate("SELF", "birthday", v, 0.65, "birthday_informal")]


@pattern("birthday_es", r"\b(?:mi cumpleaños es(?: el)?|cumplo años el)\s+(?P<val>[^,.!?]{3,40})")
def _birthday_es(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "birthday", v, 0.85, "birthday_es")]


@pattern("age", r"\bi'?m\s+(\d{1,2})\s+years?\s+old")
def _age(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "age", m.group(1), 0.9, "age")]


@pattern("family", rf"\bmy\s+(?P<rel>sister|brother|mother|mom|father|dad|wife|husband|partner|daughter|son|cousin|twin)(?:'s name)?\s+(?:is|is called)\s+(?P<val>{NAME})")
def _family(m, ctx, sp, ts, sent):
    rel = FAMILY_MAP.get(m.group("rel").lower(), "friend")
    return [Candidate("SELF", rel, clean_value(m.group("val")), 0.9, "family")]


@pattern("family2", rf"\bmy\s+(?P<rel>sister|brother|mother|mom|father|dad|wife|husband|partner|daughter|son|cousin|twin)\s+(?P<val>{NAME})\b")
def _family2(m, ctx, sp, ts, sent):
    rel = FAMILY_MAP.get(m.group("rel").lower(), "friend")
    return [Candidate("SELF", rel, clean_value(m.group("val")), 0.88, "family2")]


@pattern("family_es", r"\b(?:tengo\s+(?:un|una)\s+(?P<rel>hermana|hermano|madre|mamá|padre|papá|esposa|esposo|pareja|hija|hijo|prima|primo)\s+(?:que se llama|llamada|llamado)\s+(?P<val>[A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+){0,2})|mi\s+(?P<rel2>hermana|hermano|madre|mamá|padre|papá|esposa|esposo|pareja|hija|hijo|prima|primo)\s+se\s+llama\s+(?P<val2>[A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+){0,2}))")
def _family_es(m, ctx, sp, ts, sent):
    rel_raw = (m.group("rel") or m.group("rel2") or "").lower()
    fam = {"hermana":"sibling","hermano":"sibling","madre":"parent","mamá":"parent","padre":"parent","papá":"parent","esposa":"spouse","esposo":"spouse","pareja":"partner","hija":"child","hijo":"child","prima":"cousin","primo":"cousin"}
    rel = fam.get(rel_raw, "friend")
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", rel, v, 0.85, "family_es")]


@pattern("is_my", rf"\b(?P<val>{NAME})\s+is\s+my\s+(?P<rel>sister|brother|mother|mom|father|dad|wife|husband|partner|friend|colleague|teammate|cousin|manager|boss)")
@pattern("name_is_my_possessive", rf"\b(?P<val>{NAME})'s\s+my\s+(?P<rel>sister|brother|mother|mom|father|dad|wife|husband|partner|friend|colleague|teammate|cousin|manager|boss)")
def _is_my(m, ctx, sp, ts, sent):
    rel = IS_MY_MAP.get(m.group("rel").lower(), "friend")
    return [Candidate("SELF", rel, clean_value(m.group("val")), 0.88, "is_my")]


@pattern("pet", rf"\bmy\s+(?P<kind>dog|cat|bird|rabbit)\s+is\s+(?:named\s+|called\s+)?(?P<val>{NAME})")
def _pet(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "has_pet", f"{m.group('kind')} named {clean_value(m.group('val'))}",
                      0.88, "pet")]


# v0.6.1: "my dog's name is Charlie" / "my dog is named Charlie" /
# "my dog is called Charlie" — the apostrophe-s + "name is" surface form
# (LongMemEval canonical Q). The base _pet pattern above requires the
# is-named/called verb form; this pattern catches the possessive variant.
@pattern("pet_named",
         rf"\bmy\s+(?P<kind>dog|cat|bird|rabbit)"
         rf"(?:'s\s+(?:name\s+is|is\s+named|is\s+called)"
         rf"|\s+is\s+(?:named|called))"
         rf"\s+(?P<val>{NAME})")
def _pet_named(m, ctx, sp, ts, sent):
    return [Candidate(
        "SELF", "has_pet",
        f"{m.group('kind')} named {clean_value(m.group('val'))}",
        0.88, "pet_named")]


@pattern("hobby", rf"\bmy hobby is\s+(?P<val>[a-z][a-z ]{{2,40}})|\bin my free time\s+i\s+(?P<val2>[a-z][a-z ]{{2,40}})")
def _hobby(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", "hobby", v, 0.8, "hobby")] if v else []


@pattern("goal", rf"\bmy goal is to\s+(?P<val>[a-z][a-z ]{{2,50}})|\bi'?m planning to\s+(?P<val2>[a-z][a-z ]{{2,50}})")
def _goal(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", "goal", v, 0.75, "goal")] if v else []


# --- projects & events -------------------------------------------------------
@pattern("works_on", rf"\bi'?m\s+(?:currently\s+)?working\s+on\s+(?P<val>{ORG})|\bi\s+work\s+on\s+(?P<val2>{ORG})")
def _works_on(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val") or m.group("val2") or "")
    return [Candidate("SELF", "works_on", v, 0.88, "works_on")] if v else []


@pattern("focused_on_project", rf"\bi'?m\s+(?:currently\s+)?(?:pouring my energy into|focused on|focusing on|spending my time on)\s+(?P<val>{ORG})")
def _focused_on(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "works_on", v, 0.84, "focused_on_project")] if v else []


@pattern("building", rf"\b(?:we'?re|we are|i'?m|i am)\s+(?:currently\s+)?building\s+(?P<val>{ORG})")
def _building(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "works_on", clean_value(m.group("val")), 0.85, "building")]


@pattern("completed", rf"\b(?:we|i)\s+(?:shipped|launched|finished|completed|released|deployed|wrapped up|closed out|wound up)\s+(?:the\s+)?(?P<val>{ORG})")
def _completed(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "completed", v, 0.88, "completed",
                      valid_to=date_in(sent, ts))]


@pattern("used_to_work", rf"\bi used to\s+(?:work|working)\s+(?:at|for)\s+(?P<val>{ORG})")
def _used_work(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "works_at", v, 0.7, "used_to_work",
                      valid_to=date_in(sent, ts) or None)]


@pattern("used_to_live", rf"\bi used to\s+live\s+in\s+(?P<val>{ORG})")
def _used_live(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "lives_in", v, 0.7, "used_to_live",
                      valid_to=date_in(sent, ts) or None)]


@pattern("no_longer_live", rf"\b(?:i\s+)?(?:don'?t|do not|no longer)\s+(?:live|reside)\s+in\s+(?P<val>{ORG})")
def _no_longer_live(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    return [Candidate("SELF", "lives_in", v, 0.75, "no_longer_live",
                      valid_to=date_in(sent, ts) or None)]


# --- third person -------------------------------------------------------------
TP_VERBS = {
    "works at": "works_at", "work at": "works_at", "worked at": "works_at",
    "joined": "works_at", "left": "left", "quit": "left",
    "lives in": "lives_in", "live in": "lives_in", "moved to": "moved_to",
    "manages": "manages", "manage": "manages", "managing": "manages",
    "uses": "uses", "use": "uses", "using": "uses",
    "prefers": "prefers", "prefer": "prefers",
    "likes": "likes", "like": "likes",
    "studied at": "studied_at", "reports to": "reports_to",
    "leads": "manages", "lead": "manages",
}
TP_RX = (rf"\b(?P<subj>{NAME})\s+(?P<verb>"
         + "|".join(re.escape(k) for k in sorted(TP_VERBS, key=len, reverse=True))
         + rf")\s+(?:the\s+)?(?P<val>{ORG}(?:\s+(?:team|group|squad|org|department|division))?)")
PATTERNS.append(("third_person", re.compile(TP_RX, re.I),
                 lambda m, ctx, sp, ts, sent: [
                     Candidate(clean_value(m.group("subj")),
                               TP_VERBS[m.group("verb").lower()],
                               clean_value(m.group("val")), 0.85, "third_person",
                               retraction=TP_VERBS[m.group("verb").lower()] == "left")]))


# Mem0/Zep-style migrated summaries: "User prefers oat milk lattes.",
# "User knows Rust." — competitor exports state facts in exactly this
# third-person shape, so the migration path needs to catch them.
SUMMARY_VERBS = {
    "prefers": "prefers", "likes": "likes", "knows": "knows",
    "uses": "uses", "lives in": "lives_in", "works at": "works_at",
    "speaks": "speaks", "owns": "owns", "enjoys": "likes",
    "hates": "dislikes", "dislikes": "dislikes",
    "studied": "studied", "plays": "plays",
    # Third-person skill attribution ("Dave has skill rust") lands on
    # the SAME has_skill relation as the first-person skill patterns,
    # so both voices retrieve identically.
    "has skill": "has_skill",
}
_SUMMARY_RX = (rf"\b(?P<subj>User|[A-Z][a-z]{{2,}})\s+(?P<verb>"
               + "|".join(re.escape(k) for k in
                          sorted(SUMMARY_VERBS, key=len, reverse=True))
               + rf")\s+(?P<val>[a-zA-Z][\w' +#.-]{{1,44}}?)"
               + rf"(?=[.!?]|$|,|\s+(?:but|and|however|so)\b)")
PATTERNS.append(("user_summary", re.compile(_SUMMARY_RX),
                 lambda m, ctx, sp, ts, sent: [
                     Candidate(clean_value(m.group("subj")),
                               SUMMARY_VERBS[m.group("verb").lower()],
                               clean_value(m.group("val")), 0.80,
                               "user_summary")]))


@pattern("team_uses", rf"\bthe\s+(?P<val>[A-Z][\w-]*(?:\s+[\w-]+)*?)\s+team\s+uses?\s+(?P<tech>[A-Za-z+#.][\w+#.]*)")
def _team_uses(m, ctx, sp, ts, sent):
    team = f"{clean_value(m.group('val'))} team"
    return [Candidate(team, "uses", clean_value(m.group("tech")), 0.88, "team_uses")]


@pattern("possessive", rf"\b(?P<subj>{NAME})'s\s+(?P<rel>sister|brother|manager|boss|team|birthday|role|job|dog|cat|wife|husband)\s+is\s+(?P<val>[^,.!?]{{2,40}})")
def _possessive(m, ctx, sp, ts, sent):
    subj = clean_value(m.group("subj"))
    rel = m.group("rel").lower()
    raw = m.group("val")
    rel_map = {"sister": "sibling", "brother": "sibling", "manager": "reports_to",
               "boss": "reports_to", "team": "member_of", "birthday": "birthday",
               "role": "role", "job": "role", "dog": "has_pet", "cat": "has_pet",
               "wife": "spouse", "husband": "spouse"}
    val = date_in(raw, ts) if rel == "birthday" and ts else clean_value(raw)
    return [Candidate(subj, rel_map.get(rel, "mentioned"), val, 0.85, "possessive")]




@pattern("role_at_org",
         rf"\bi'?m\s+(?:a|an)\s+(?P<role>[a-z][a-z /-]{{2,40}}?)\s+at\s+(?P<val>{ORG})")
def _role_at_org(m, ctx, sp, ts, sent):
    out = [Candidate("SELF", "works_at", clean_value(m.group("val")), 0.9,
                     "role_at_org")]
    # "I'm a software engineer at Netflix" carries BOTH the org and the
    # occupation — the role must not be silently dropped, or "what does
    # X do for a living?" becomes unanswerable.
    rv = clean_value(m.group("role"))
    if rv.lower() not in ROLE_BLOCK:
        out.append(Candidate("SELF", "role", rv, 0.85, "role_at_org"))
    return out


@pattern("been_working", rf"\bi'?ve\s+been\s+(?:working\s+)?at\s+(?P<val>{ORG})")
def _been_working(m, ctx, sp, ts, sent):
    # "I've been working at X since March 2024" — the since-clause dates
    # the START of the employment interval (not the session date).
    vf = date_in(sent, ts) if re.search(r"\bsince\b", sent, re.I) else None
    return [Candidate("SELF", "works_at", clean_value(m.group("val")), 0.9,
                      "been_working", valid_from=vf)]


@pattern("instruction", rf"\b(?:please\s+)?(?:always|never)\s+(?P<val>[a-z][a-z ]{{3,60}}?)(?=[.!?]|$)")
def _instruction(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    if v.lower() in ROLE_BLOCK:
        return []
    return [Candidate("SELF", "instruction", m.group(0).strip().rstrip(".!").lower(),
                      0.78, "instruction")]


@pattern("from_now_on", rf"\bfrom now on[,.]?\s*(?:please\s+)?(?P<val>[a-z][a-z ]{{3,60}}?)(?=[.!?]|$)")
def _from_now_on(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "instruction", "from now on " + clean_value(m.group("val")),
                      0.78, "from_now_on")]


@pattern("keep_responses_short", rf"\b(?:please\s+)?(?:keep|make)\s+(?:(?:your|my|the|our)\s+)?(?:answers|responses|replies|messages|things|stuff|chats|conversations|it)\s+(?:short|brief|concise|to the point)\b")
def _keep_short(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "instruction", "keep responses brief", 0.78, "keep_responses_short")]


# --- assistant (second person about the user) --------------------------------
@pattern("you_work", rf"\byou\s+(?:mentioned\s+)?(?:work|worked|working)\s+(?:at|for)\s+(?P<val>{ORG})")
def _you_work(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "works_at", clean_value(m.group("val")), 0.75, "you_work")]


@pattern("you_live", rf"\byou\s+(?:live|lived)\s+in\s+(?P<val>{ORG})")
def _you_live(m, ctx, sp, ts, sent):
    return [Candidate("SELF", "lives_in", clean_value(m.group("val")), 0.75, "you_live")]


# --- generic event with date --------------------------------------------------
EVENT_START = re.compile(r"\b(?:i|we)\s+(?P<vp>[a-z][a-z' -]{2,60})", re.I)


import re as _re2
_DATE_GATE = _re2.compile(
    r"\d|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|yesterday|today|"
    r"tomorrow|last|ago", _re2.I)


def extract_events(sent: str, sp: tuple[int, int], ts: datetime | None,
                   ctx: ExtractionContext) -> list[Candidate]:
    if ts is None or not _DATE_GATE.search(sent):
        return []
    dates = find_dates(sent, ts)
    if not dates:
        return []
    m = EVENT_START.search(sent)
    if not m:
        return []
    vp = m.group("vp").strip()
    # strip a trailing date surface from the verb phrase
    for d in dates:
        surf = d["surface"].strip()
        if surf and surf.lower() in vp.lower():
            vp = re.sub(re.escape(surf), "", vp, flags=re.I).strip()
    _MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
    for _ in range(3):
        vp = re.sub(r"\s+(?:on|in|at|since|ago|back|last|this|next)\s*$", "", vp, flags=re.I).strip()
        vp = re.sub(rf"\s+(?:{_MONTHS})\s*$", "", vp, flags=re.I).strip()
        vp = re.sub(r"\s+\d{1,4}(?:st|nd|rd|th)?\s*$", "", vp).strip()
        vp = re.sub(r"\s+(?:week|month|year|day)s?\s*$", "", vp, flags=re.I).strip()
    vp = re.sub(r"\s+", " ", vp)
    if len(vp) < 4 or vp.split()[0] in ("will", "would", "hope", "want", "plan"):
        return []
    # conversational fluff is not a memorable life event
    _JUNK = re.compile(
        r"^(?:read|reads|watch|watches|watched|see|saw|seen|hear|heard|"
        r"think|thinks|thought|look|looked|talk|talked|remember|"
        r"was|were|am|be|been)\b", re.I)
    if _JUNK.match(vp):
        return []
    return [Candidate("SELF", "event", vp, 0.7, "event",
                      valid_from=dates[0]["iso"],
                      span=(sp[0] + m.start(), sp[0] + m.end()))]


# --- label-value form (BEAM-10M user_profile bullets) ---------------------
# BEAM-10M's user_profile uses "Name: X / Age: Y / Location: Z / Profession: P"
# form (label-value pairs separated by a colon). This is a different surface
# than the conversational "My name is X" form — the user_profile section is
# a structured profile, not a chat message. The patterns below extract facts
# from that structured form so the μ=0 extractor can score on BEAM-10M
# ground-truth facts.
#
# Confidence is 0.90 (vs 0.95 for "my name is X") because the profile
# form doesn't establish first-person attribution as strongly as a
# user saying "my name is X" in their own chat turn — the profile
# could be metadata about another user. The writer's quarantine /
# sandbox layer still applies.
@pattern("profile_name",
         rf"^\s*•?\s*Name:\s+(?P<val>{NAME})\s*$")
def _profile_name(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    target = ctx.subject_name or "SELF"
    rel = "name" if ctx.subject_name is None else "alias"
    return [Candidate(target, rel, v, 0.90, "profile_name")]


@pattern("profile_age",
         rf"^\s*•?\s*Age:\s+(?P<val>\d+)\s*(?:years?\s*old)?\s*$")
def _profile_age(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    target = ctx.subject_name or "SELF"
    return [Candidate(target, "age", v, 0.88, "profile_age")]


@pattern("profile_gender",
         rf"^\s*•?\s*Gender:\s+(?P<val>male|female|non-binary|other)\s*$")
def _profile_gender(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    target = ctx.subject_name or "SELF"
    return [Candidate(target, "gender", v, 0.88, "profile_gender")]


@pattern("profile_location",
         rf"^\s*•?\s*Location:\s+(?P<val>[^\n]+?)\s*$")
def _profile_location(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    target = ctx.subject_name or "SELF"
    return [Candidate(target, "location", v, 0.88, "profile_location")]


@pattern("profile_profession",
         rf"^\s*•?\s*Profession:\s+(?P<val>[^\n]+?)\s*$")
def _profile_profession(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    target = ctx.subject_name or "SELF"
    return [Candidate(target, "profession", v, 0.88, "profile_profession")]


# --- relationship bullets (BEAM-10M user_relationships) ------------------
# The user_relationships section uses bullet form like:
#   • Alicia (female, age 80)
# under a header like "PARENTS & GUARDIANS:" — we match the bullet+name
# but the section header sets the relation. Since we don't track state
# across matches in the pattern layer (the ExtractionContext doesn't
# see the section header), we emit these as "related_to" with the name
# as the value. A post-process pass (in the writer) could resolve
# section→relation by re-reading the user_relationships text.
@pattern("profile_relative",
         rf"^\s*•\s+(?P<val>{NAME})\s*\(.*?\)\s*$")
def _profile_relative(m, ctx, sp, ts, sent):
    v = clean_value(m.group("val"))
    target = ctx.subject_name or "SELF"
    # we don't know the section here; emit as 'related_to' so the
    # fact is stored and the relation can be re-classified later.
    return [Candidate(target, "related_to", v, 0.75,
                       "profile_relative")]


# --- section-aware kinship extraction (BEAM-10M user_relationships) -----------
# The previous `profile_relative` pattern emitted every kinship bullet as
# `related_to` because it didn't know which section header the bullet was
# under. The fix is a multi-line pattern that captures the section header
# + bullet as one regex, so the relation can be derived from the header
# in the same pass.
#
# BEAM-10M user_relationships section looks like:
#   PARENTS & GUARDIANS:
#   • Alicia (female, age 80)
#   • John (male, age 82)
#   ROMANTIC PARTNER:
#   • Chris (35, software engineer)
#   CHILDREN:
#   • Brittany (12)
#   • Maria (8)
#   SIBLINGS:
#   • Sam (28, lawyer)
#   FRIENDS:
#   • Bob (40, teacher)
#
# Section→relation map (BEAM-10M canonical headers):
_KINSHIP_SECTIONS = {
    "PARENTS & GUARDIANS": "parent",
    "PARENTS": "parent",
    "GUARDIANS": "parent",
    "ROMANTIC PARTNER": "partner",
    "ROMANTIC PARTNERS": "partner",
    "PARTNER": "partner",
    "PARTNERS": "partner",
    "SPOUSE": "spouse",
    "CHILDREN": "child",
    "CHILD": "child",
    "SIBLINGS": "sibling",
    "SIBLING": "sibling",
    "FRIENDS": "friend",
    "FRIEND": "friend",
    "COLLEAGUES": "colleague",
    "COLLEAGUE": "colleague",
    "COWORKERS": "colleague",
    "EXTENDED FAMILY": "family",
    "GRANDPARENTS": "parent",  # grandparent is a parent role
    "GRANDCHILDREN": "child",
    "NEPHEWS & NIECES": "sibling",  # sibling lineage
    "IN-LAWS": "family",
}
# Build one big alternation of section headers (longest first so
# "PARENTS & GUARDIANS" beats "PARENTS")
_KINSHIP_HEADERS = sorted(_KINSHIP_SECTIONS.keys(), key=len, reverse=True)
_KINSHIP_HEADERS_RE = "|".join(
    re.escape(h).replace(r"\ ", r"\s+") for h in _KINSHIP_HEADERS)


@pattern("profile_kinship_section",
         rf"(?P<section>{_KINSHIP_HEADERS_RE})\s*:\s*\n"
         rf"(?P<bullets>(?:\s*•\s+{NAME}\s*\([^)]*\)\s*\n?)+)")
def _profile_kinship_section(m, ctx, sp, ts, sent):
    """Section-aware kinship extraction.

    Matches a whole section header + bullet block, emits one Candidate
    per bullet with the section-derived relation. This replaces the
    lossy `related_to` fallback that the single-line `profile_relative`
    pattern was emitting.
    """
    section_raw = m.group("section")
    # normalize header to canonical form (collapse whitespace, uppercase)
    section_key = re.sub(r"\s+", " ", section_raw).strip().upper()
    relation = _KINSHIP_SECTIONS.get(section_key)
    if relation is None:
        # try matching by prefix (e.g. "PARENTS & GUARDIANS" might have
        # spacing differences)
        for h in _KINSHIP_HEADERS:
            if h in section_key:
                relation = _KINSHIP_SECTIONS[h]
                break
    if relation is None:
        return []  # unknown section — leave to single-line pattern
    bullets = m.group("bullets")
    target = ctx.subject_name or "SELF"
    out: list[Candidate] = []
    # iterate bullets within the section
    for bm in re.finditer(rf"•\s+(?P<val>{NAME})\s*\([^)]*\)", bullets):
        v = clean_value(bm.group("val"))
        if v and len(v) >= 2:
            out.append(Candidate(target, relation, v, 0.85,
                                 "profile_kinship_section"))
    return out
