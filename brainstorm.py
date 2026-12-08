"""Brainstorm pipeline: generate wide, critique, select in code.

  1. generate ~20 candidates (each tagged with a format, trend, setting, main other character, premise, punchline)
  2. code checks: title shape and length, format in the catalog, trend not used as a speaker, not similar to history
  3. critique pass (separate model call) scores every survivor 1-5 on five points
  4. greedy select in code: unique format / title pattern / trend / setting / other character, max 1 quoted-denial title,
     at most half the batch on a trend
  5. one refill pass for the formats that are still missing

The model only supplies raw material: every rule above is enforced here, not trusted from the model's tags.
"""
import json
import re
import time
import unicodedata
from pathlib import Path

import script_check

APP = Path(__file__).resolve().parent
CATALOG = APP / "idea_formats.json"
HISTORY = APP / "data" / "idea_history.json"
LOG = APP / "data" / "brainstorm_log.json"

BATCH = 8
CANDIDATES = 20
TITLE_MAX = 70          # characters, without hashtags
SIM = 0.5               # Jaccard on content words: near-duplicate
SIM_DISMISSED = 0.35    # dismissed ideas: "never anything like this again"
SIM_PREMISE = 0.4       # premises are longer, so a lower overlap already means "same idea"
MIN_SENSE, MIN_TOTAL = 4, 18
PREMISES_TO_MODEL = 60

STOP = set("""pov a an the and or but of to in on at for with from by is are was were be been it its it's this that these those
you your you're youre yours u he his him she her they them their we our i me my just so very really too then than when who what
says said say tell tells told gets get got only one again all every everyone some no not do does did have has had as into out up
about like after before while over still""".split())
QUOTED = re.compile(r"[\"“”]([^\"“”]{2,60})[\"“”]|(?:^|\s)['‘]([^'‘’]{2,60})['’](?=\s|$|[!?.,])")
DENIAL_WORDS = re.compile(r"\b(?:just|only|totally|definitely|nothing|fine|normal|not|probably|obviously)\b", re.I)
SAYS_IS = re.compile(r"\b(?:says|said|swears|promises|insists)\b.{0,40}\b(?:is|it's|it’s|was|are)\b.{0,25}\b(?:just|only|totally|definitely|nothing|fine|normal)\b", re.I)
SPEAK_VERBS = r"(?:says|said|tells|told|asks|thinks|counts|explains|announces|warns|whispers|yells|screams|promises|insists|knows|wants|is saying|tries)"


# ------------------------------------------------------------------ catalog
def catalog():
    c = json.loads(CATALOG.read_text())
    for p in c["title_patterns"]:
        p["re"] = re.compile(p["regex"], re.I)
    return c


def formats_for(mode, cat=None):
    cat = cat or catalog()
    return [f for f in cat["formats"] if mode in f["modes"]]


def clean_title(t):
    t = re.sub(r"\s*#\S+", "", str(t or "")).strip()
    return re.sub(r"^pov\s*:\s*", "POV: ", t, flags=re.I)


def strip_emoji(t):
    return "".join(ch for ch in t if not (unicodedata.category(ch) in ("So", "Sk", "Cf") or ord(ch) >= 0x1F000 or ch in "️‍")).strip()


def pattern_of(title, cat):
    for p in cat["title_patterns"]:
        if p["re"].search(title):
            return p
    return cat["title_patterns"][-1]


def is_denial(title):
    """'says X is just Y' or any quoted explanation/denial."""
    if SAYS_IS.search(title):
        return True
    for m in QUOTED.finditer(title):
        q = m.group(1) or m.group(2) or ""
        if DENIAL_WORDS.search(q) or re.match(r"\s*(?:it'?s|that'?s|that was|it was)\b", q, re.I):
            return True
    return False


def norm_setting(s, cat):
    s = (s or "").lower().strip()
    for name in sorted(cat["settings"], key=len, reverse=True):
        if name in s:
            return name
    return s or "?"


def norm_character(s, cat):
    s = " " + re.sub(r"[^a-z ]", " ", (s or "").lower()) + " "
    best = None
    for role, words in cat["characters"].items():
        for w in words:
            if f" {w} " in s and (best is None or len(w) > best[1]):
                best = (role, len(w))
    return best[0] if best else (s.strip() or "?")


# ------------------------------------------------------------------ similarity
def words(t):
    t = strip_emoji(t).lower().replace("’", "'").replace("‘", "'")
    return [w.strip("'") for w in re.findall(r"[a-z0-9']+", t) if w.strip("'")]


def stem(w):
    w = re.sub(r"'s$", "", w)
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def content(t):
    return {stem(w) for w in words(t) if w not in STOP and len(w) > 1}


def jaccard(a, b):
    a, b = content(a), content(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def lead(title, cat):
    """First 4 words after 'POV:' and the pattern's own fixed words (so a pattern can be used more than once ever)."""
    p = pattern_of(title, cat)
    w = words(re.sub(r"^POV:\s*", "", title))
    return tuple(w[p["fixed"]:p["fixed"] + 4])


def quotes(t):
    return {" ".join(words(m.group(1) or m.group(2) or "")) for m in QUOTED.finditer(t)} - {""}


def too_similar(c, other, cat, dismissed=False):
    """Reason string if candidate c is a near-duplicate of other (a candidate or a history entry), else None."""
    th = SIM_DISMISSED if dismissed else SIM
    jt = jaccard(c["title"], other.get("title", ""))
    if jt >= th:
        return f"title overlaps {jt:.2f} with “{other.get('title')}”"
    if c.get("premise") and other.get("premise"):
        jp = jaccard(c["premise"], other["premise"])
        if jp >= min(th, SIM_PREMISE):
            return f"premise overlaps {jp:.2f} with “{other.get('title')}”"
    qa, qb = quotes(c["title"]), quotes(other.get("title", ""))
    if qa & qb:
        return f"same quoted line as “{other.get('title')}”"
    la, lb = lead(c["title"], cat), lead(other.get("title", ""), cat)
    if len(la) == 4 and la == lb:
        return f"starts like “{other.get('title')}”"
    if other.get("format") and c["format"] == other.get("format") and c["setting"] == other.get("setting") \
            and (c.get("trend") or "") == (other.get("trend") or ""):
        return f"same format + setting + trend as “{other.get('title')}”"
    if dismissed and other.get("format") == c["format"] and other.get("setting") == c["setting"]:
        return f"like a dismissed idea (“{other.get('title')}”)"
    return None


# ------------------------------------------------------------------ history
def read_json(p, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def history():
    return read_json(HISTORY, [])


def remember(items, dismissed=False):
    """Add ideas to the history (by id); dismissed=True marks them as 'never like this again'."""
    h = history()
    by_id = {x.get("id"): x for x in h if x.get("id")}
    for it in items:
        e = by_id.get(it.get("id"))
        if e:
            if dismissed:
                e["dismissed"] = True
            continue
        e = {k: it.get(k) for k in ("id", "title", "premise", "fmt", "setting", "trend", "other", "mode", "batch", "mechanic", "props",
                                    "family", "punchline")}
        e["format"] = e.pop("fmt")
        e["premise"] = e["premise"] or it.get("noncha", "")
        e["shown"] = it.get("created", time.time())
        e["dismissed"] = dismissed
        h.append(e)
        by_id[e["id"]] = e
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(h, ensure_ascii=False, indent=1))


def script_entries(scripts_dirs):
    out = []
    for d in scripts_dirs:
        for f in sorted(Path(d).glob("*.md")):
            t = f.read_text()
            m = re.search(r"^\s*Title:\s*(.+)$", t, re.M)
            dsc = re.search(r"^\s*Description:\s*(.+)$", t, re.M)
            if m:
                out.append({"title": clean_title(m.group(1)), "premise": clean_title(dsc.group(1)) if dsc else "", "source": "script"})
    return out


# ------------------------------------------------------------------ prompts
GENERATE = """You brainstorm YouTube Shorts for the channel "Noncha": Roblox-style 3D animated POV comedy, max 30 seconds, vertical.
Noncha is a boy (he/him), a cocky, expressive teen in a blue UwU puffer and black sunglasses on his head.

AUDIENCE: kids and teens in the US (8-15). Adults watch too, so light dark humour is fine. It must be kid-safe and
advertiser-friendly: nothing sexual, no drugs, no real brands, no real people, no gore. Every idea must make sense to a
12-year-old on the FIRST read of the title.

WHAT MAKES A 30 s ROBLOX SHORT WORK
- an instant hook: the title and first second show the situation, no setup speech
- ONE clear joke with a real twist, built in small visual steps; the punchline is something you SEE (a reveal shot, a reaction,
  an object), not a line that explains the joke
- relatable: school, siblings, parents, sleepovers, food, gaming, holidays; or a joke that only works inside Roblox
- 2-4 characters, one location (two at most), everything can be animated in Roblox
- avoid the first idea that comes to mind: if a joke is common, familiar or predictable, twist it further

GOOD IDEAS (why they work)
1. "POV: you only wanted ONE cookie before dinner 🍪" (escalation). Noncha sneaks one cookie; the jar squeaks, he knocks a pan, the dog barks,
   the smoke alarm goes off. Punchline: the whole family is standing behind him in silence. Clear in one read, every step is visual.
2. "POV: your dog grounds you 💀" (role reversal). Noncha comes home late; the dog sits in dad's chair with reading glasses and points at the clock.
   Punchline: the dog takes his phone and walks off with it. A simple swap, played completely straight.
3. "POV: you forgot to anchor your house 🏠" (Roblox-native). Noncha proudly finishes his build and invites mom in; she closes the door
   and the whole house slowly slides down the hill with her inside. Only works in Roblox, and the punchline is pure picture.

BAD IDEAS (never like this)
1. "POV: DONT SPLASH says the floor is totally dry 💀": a GAME cannot talk. Using a trend as the speaker makes no sense.
2. "POV: The Christmas countdown says only 3 sleeps left": a countdown is not a character, and there is no joke and no punchline.
3. "POV: Dad says the thing in the Christmas tree lot is 'just a tree' 💀": the "X says Y is just Z" template. Fine once, but not as the default shape.

RECURRING CAST: prefer these characters (use their names/roles); only bring in someone else when the idea really needs it:
{cast}

TRENDS THIS WEEK (name · type). Rules:
- game = the SETTING: Noncha and the others are playing it or are inside it. NEVER a speaker, narrator or character.
- slang / meme = something a character says or does, used naturally, max once in the idea
- event = timing or context (winter break, Christmas)
- an idea uses 0 or 1 trend. Of your {n} candidates, about {n_trend} use a trend, and at least {n_game} of those are a GAME used as the setting.
{trends}

FORMATS: use ONLY these format ids. {format_rule}
{formats}
At least {n_roblox} candidates must use a Roblox-native format (respawn, lag, obby_fail, admin_commands, avatar_swap, server_empty,
badge_popup, build_tools), if those ids are in the list above.

MECHANIC: name the core joke mechanic of each idea with EXACTLY one label from this list, and use a different mechanic for every candidate:
{mechanics}

PROPS: list the 1-3 key props or visual gags the punchline depends on (short nouns, e.g. "sunglasses", "blue paint", "claw machine").
Use different props in every candidate, and avoid these props used recently: {recent_props}

TITLE SHAPES: vary them. Title starts with "POV:", ends with exactly one emoji, max {title_max} characters, no hashtags. It must make
people want to see the end, without spoiling the punchline. At most {per_pattern} titles per shape, max 1 title with a quoted denial:
{patterns}

SETTING: pick from {settings} (or the trending game, written as its name). Use a different setting for every candidate.
{map_rule}
{mode_rule}
{extra}
NEVER repeat or closely rephrase any of these earlier ideas (✗ = the user rejected it, so nothing like it at all):
{avoid}

Give {n} candidates. Return ONLY a JSON array of objects:
{{"format": format id, "mechanic": label from the list, "trend": exact trend name or "", "trend_role": "setting|line|timing|" ,
 "setting": ..., "other": main other character, "title": ..., "premise": one sentence situation,
 "punchline": the visual punchline in one sentence, "props": ["..."], "noncha": one short sentence on Noncha's role}}
No other text."""

SUS_MODE = """MODE: SUS. The joke is a strange, slightly "sus" moment that is never said out loud: something is off, an explanation doesn't add up,
and the last shot shows the truth. Keep it implied and ambiguous only, never sexual. It can also be spooky or gross instead of sus."""

RANK = """You are a strict comedy editor for a kids' YouTube Shorts channel (Roblox POV comedy, max 30 s, US kids and teens 8-15).
Below are {n} candidate ideas. RANK them all against each other, from best (1) to worst ({n}). Judge: does it make sense on first read,
is the punchline actually funny and surprising, can it be SHOWN in Roblox animation, does it fit in 30 s, is it kid-safe.

For every idea give a "verdict":
- "keep" when it is genuinely good, or
- exactly one of "common", "familiar", "predictable", "no real twist", "flat", "random" for the weakest ideas.
Use a reject verdict for roughly the bottom third only (the ideas you would really cut), not for every small flaw.
"critique": one short honest sentence. For "keep" ideas do not use any of those six reject words in the sentence.
- "sense": 1-5, 5 = a 12-year-old gets it instantly; 1 = confusing (e.g. a game or a countdown talking)
- "safe": 1-5, kid-safe and advertiser-friendly (anything sexual, drugs, real brands, cruelty = 1)
- "curiosity": 1-5 for the TITLE alone: makes you want to see the end, doesn't spoil the punchline

Ideas:
{items}

Return ONLY a JSON array with every id exactly once, best first:
[{{"id": ..., "rank": 1, "verdict": "keep", "sense": n, "safe": n, "curiosity": n, "critique": "..."}}]"""

REJECT_WORDS = re.compile(r"(?<!not )(?<!n't )(?<!never )\b(common|familiar|predictable|no real twist|flat|random)\b", re.I)


def json_array(text):
    i, j = text.find("["), text.rfind("]")
    if i == -1 or j <= i:
        raise ValueError("Claude gave no list back")
    return json.loads(text[i:j + 1], strict=False)  # models sometimes put raw newlines in strings


def trend_type(t):
    ty = (t.get("type") or "").lower()
    return {"moment": "meme", "holiday": "event"}.get(ty, ty if ty in ("game", "slang", "meme", "event") else "meme")


def avoid_lines(hist, scripts, extra_items=()):
    rows = []
    for x in list(extra_items) + list(reversed(hist)):
        if len(rows) >= PREMISES_TO_MODEL:
            break
        mark = "✗ " if x.get("dismissed") else ""
        p = x.get("premise") or ""
        rows.append(f"- {mark}{x.get('title', '')}" + (f" — {p[:110]}" if p else ""))
    for s in scripts[-25:]:
        rows.append(f"- {s['title']}")
    return "\n".join(rows) or "(none yet)"


def batches(hist):
    """History grouped by batch id, oldest first."""
    out = []
    for h in hist:
        if not h.get("batch"):
            continue
        if not out or out[-1][0] != h["batch"]:
            out.append((h["batch"], []))
        out[-1][1].append(h)
    return out


GENERIC_PROPS = {"noncha", "face", "eye", "hand", "camera", "screen", "room", "kid", "everyone", "reaction", "silence", "shot"}


def prop_set(props):
    out = set()
    for p in props or []:
        w = [stem(x) for x in words(str(p)) if x not in STOP]
        if w and " ".join(w) not in GENERIC_PROPS:
            out.add(" ".join(w))
    return out


def props_overlap(a, b):
    """Two prop sets overlap when a prop matches or shares its head noun ('blue paint' ~ 'paint')."""
    for x in a:
        for y in b:
            if x == y or x.split()[-1] == y.split()[-1]:
                return f"{x} ~ {y}"
    return None


# ------------------------------------------------------------------ checks
def check_candidate(raw, ctx):
    """Normalise one model candidate; return (candidate, None) or (None, reason)."""
    cat, trends = ctx["cat"], ctx["trends"]
    if not isinstance(raw, dict) or not raw.get("title"):
        return None, "no title"
    c = {k: script_check.strip_map(str(raw.get(k) or "")).strip() for k in ("format", "trend", "trend_role", "setting", "other", "title", "premise",
                                                   "punchline", "noncha", "mechanic")}
    c["title"] = clean_title(c["title"])
    c["props"] = sorted(prop_set(raw.get("props") if isinstance(raw.get("props"), list) else []))
    fmt = {f["id"]: f for f in ctx["allowed"]}.get(c["format"])
    if not fmt:
        return None, f"format “{c['format']}” not allowed here"
    c["family"] = fmt.get("family", "")
    if not c["title"].startswith("POV:"):
        return None, "title does not start with POV:"
    if len(strip_emoji(c["title"])) > TITLE_MAX:
        return None, f"title longer than {TITLE_MAX} characters"
    mech = {m.lower(): m for m in cat.get("mechanics", [])}
    if c["mechanic"].lower() not in mech:
        return None, f"mechanic “{c['mechanic']}” is not in the list"
    c["mechanic"] = mech[c["mechanic"].lower()]
    if not c["props"]:
        return None, "no props listed"
    names = {t["name"].lower(): t for t in trends}
    if c["trend"] and c["trend"].lower() not in names:
        c["trend"] = ""
    text = f"{c['title']} {c['premise']} {c['punchline']}".lower()
    used = [t for n, t in names.items() if re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", text)]
    if c["trend"]:
        used = [names[c["trend"].lower()]] + [t for t in used if t["name"].lower() != c["trend"].lower()]
    if len(used) > 1:
        return None, "uses more than one trend: " + ", ".join(t["name"] for t in used)
    c["trend"] = used[0]["name"] if used else ""
    c["trend_type"] = trend_type(used[0]) if used else ""
    raw_setting = c["setting"]
    c["setting"] = norm_setting(c["setting"], cat)
    if c["trend"]:
        n = re.escape(c["trend"].lower())
        speaker = re.search(rf"(?<![a-z0-9]){n}(?![a-z0-9])[^.!?]{{0,20}}\b{SPEAK_VERBS}\b", text) \
            or c["trend"].lower() in (raw.get("other") or "").lower()
        if speaker:
            return None, f"trend “{c['trend']}” is used as a speaker"
        if c["trend_type"] == "game":
            if c["trend_role"] not in ("setting", "") and c["trend"].lower() not in raw_setting.lower():
                return None, f"game “{c['trend']}” is not the setting"
            c["setting"] = c["trend"].lower()  # the game IS the place
            c["trend_role"] = "setting"
    c["other"] = norm_character(c["other"], cat)
    p = pattern_of(c["title"], cat)
    c["pattern"] = p["id"]
    c["denial"] = is_denial(c["title"])
    for h in ctx["history"]:
        r = too_similar(c, h, cat, dismissed=bool(h.get("dismissed")))
        if r:
            return None, "history: " + r
    for s in ctx["scripts"]:
        r = too_similar(c, s, cat)
        if r:
            return None, "saved script: " + r
    for h in ctx["recent_mech"]:
        if h.get("mechanic") == c["mechanic"]:
            return None, f"mechanic “{c['mechanic']}” used recently (“{h.get('title')}”)"
    for h in ctx["recent_props"]:
        r = props_overlap(set(c["props"]), set(h.get("props") or []))
        if r:
            return None, f"prop {r} used recently (“{h.get('title')}”)"
    return c, None


def conflict(c, k, cat, fixed_format=None):
    if not fixed_format and k["format"] == c["format"]:
        return "format already used"
    if k["pattern"] == c["pattern"]:
        return f"title pattern “{c['pattern']}” already used"
    if c["trend"] and k["trend"] == c["trend"]:
        return "trend already used"
    if k["setting"] == c["setting"]:
        return f"setting “{c['setting']}” already used"
    if k["mechanic"] == c["mechanic"]:
        return f"mechanic “{c['mechanic']}” already used"
    r = props_overlap(set(c["props"]), set(k["props"]))
    if r:
        return f"prop {r} already used"
    return too_similar(c, k, cat)


def select(cands, chosen, cat, target, stale, quotas, fixed_format=None, on_pick=None):
    """Greedy by rank, in passes so the quotas (Roblox-native, trends, game setting) get filled first and
    formats from the previous 2 batches (stale) are only used when nothing else fits."""
    log = {}
    max_trend = quotas["max_trend"]

    def add(c):
        if len(chosen) >= target or c in chosen:
            return False
        for k in chosen:
            why = conflict(c, k, cat, fixed_format)
            if why:
                log[c["title"]] = why
                return False
        if c["denial"] and any(k["denial"] for k in chosen):
            log[c["title"]] = "second quoted-denial title"
            return False
        if c["trend"] and sum(1 for k in chosen if k["trend"]) >= max_trend:
            log[c["title"]] = f"already {max_trend} trend ideas"
            return False
        chosen.append(c)
        log.pop(c["title"], None)
        if on_pick:
            on_pick(c)
        return True

    ranked = sorted(cands, key=lambda x: x["rank"])
    fresh = [c for c in ranked if c["format"] not in stale]
    count = lambda pred: sum(1 for k in chosen if pred(k))
    is_rb = lambda c: c["family"] == "roblox"
    is_game = lambda c: c["trend_type"] == "game"
    is_trend = lambda c: bool(c["trend"])
    for pred, need in ((is_rb, quotas["roblox"]), (is_game, quotas["game"]), (is_trend, quotas["trend"])):
        for pool in (fresh, ranked):
            for c in pool:
                if count(pred) >= need:
                    break
                if pred(c):
                    add(c)
    for pool in (fresh, ranked):
        for c in pool:
            add(c)
    for c in cands:
        if c not in chosen and c["title"] not in log:
            log[c["title"]] = "batch full"
    return log


# ------------------------------------------------------------------ pipeline
def run(model, mode, trends, extra="", scripts_dirs=(), like=None, surprise=False, target=BATCH, cast="",
        progress=None, on_pick=None, script_ideas=()):
    """model(prompt) -> text. Returns (ideas, report). progress(text) and on_pick(candidate) report as it goes."""
    from concurrent.futures import ThreadPoolExecutor
    progress = progress or (lambda *_: None)
    cat = catalog()
    hist = history()
    scripts = script_entries(scripts_dirs)
    allowed = formats_for(mode, cat)
    bs = batches(hist)
    stale = {h.get("format") for _, items in bs[-2:] for h in items}  # formats of the previous 2 batches
    fixed_format = None
    if like:  # "more like this": same format, everything else different
        fixed_format = like["fmt"]
        allowed = [f for f in cat["formats"] if f["id"] == fixed_format]
        target, stale = 3, set()
    elif surprise:  # only formats not used in the last 20 ideas
        recent = {h.get("format") for h in hist[-20:]}
        fresh = [f for f in cat["formats"] if f["id"] not in recent]
        allowed = fresh if len(fresh) >= 4 else sorted(cat["formats"], key=lambda f: max(
            [i for i, h in enumerate(hist) if h.get("format") == f["id"]] or [-1]))[:10]
        target = min(target, len(allowed))
    # never a format from the batch right before; in sus mode borrow pov formats when the sus ones run out
    prev1 = {h.get("format") for h in bs[-1][1]} if bs and not fixed_format else set()
    if prev1:
        rest = [f for f in allowed if f["id"] not in prev1]
        if len(rest) < target + 2 and not surprise:
            rest += [f for f in cat["formats"] if f["id"] not in prev1 and f not in rest]
        if len(rest) >= target:
            allowed = rest
    # least recently used first
    last_use = {f["id"]: max([i for i, h in enumerate(hist) if h.get("format") == f["id"]] or [-1]) for f in allowed}
    allowed = sorted(allowed, key=lambda f: (f["id"] in stale, last_use[f["id"]]))
    labelled = [h for h in hist if h.get("mechanic")] + list(script_ideas)
    recent_mech = labelled[-40:]
    recent_props = [h for _, items in bs[-3:] for h in items] + list(script_ideas)[-10:]
    ctx = {"cat": cat, "trends": trends, "history": hist, "scripts": scripts, "allowed": allowed,
           "recent_mech": recent_mech, "recent_props": recent_props}
    has_game = any(trend_type(t) == "game" for t in trends)
    has_rb = any(f.get("family") == "roblox" for f in allowed)
    quotas = {"roblox": 2 if has_rb and not fixed_format else 0, "game": 1 if has_game and not fixed_format else 0,
              "trend": 2 if trends and not fixed_format else 0, "max_trend": 3}
    report = {"mode": mode, "extra": extra, "surprise": surprise, "started": time.time(), "rejected": [], "ranks": {}, "passes": 0,
              "stale_formats": sorted(stale)}
    chosen, seen = [], []
    used_props = sorted({p for h in recent_props for p in (h.get("props") or [])})

    def gen_prompt(fmts, n, note=""):
        trend_lines = "\n".join(f"- {t['name']} · {trend_type(t)}" for t in trends) or "- (no trends this week)"
        return GENERATE.format(
            trends=trend_lines, n=n, n_trend=max(2, round(n * 0.35)), n_game=max(1, n // 5), n_roblox=max(2, n // 4),
            format_rule=("Every candidate uses this one format; make everything else different." if fixed_format else
                         f"Use every format at least once and at most {max(1, -(-n // len(fmts)))} times; the list is in order of preference."),
            formats="\n".join(f"- {f['id']}: {f['name']}{' (Roblox-native)' if f.get('family') == 'roblox' else ''}. {f['structure']} Example: {f['example']}"
                              for f in fmts),
            mechanics="\n".join("- " + m for m in cat["mechanics"] if m not in {h.get("mechanic") for h in recent_mech}),
            recent_props=", ".join(used_props) or "(none)",
            title_max=TITLE_MAX, per_pattern=1 if n <= 10 else 2,
            patterns="\n".join(f"- {p['name']}" for p in cat["title_patterns"] if p["id"] != "other"),
            settings=", ".join(cat["settings"]), cast=cast or "Noncha, his little brother, big sister, mom, dad, best friend",
            mode_rule=SUS_MODE if mode == "sus" else "", map_rule=script_check.MAP_RULE,
            extra=(f"Direction from the user: {extra}\n" if extra.strip() else "") + note,
            avoid=avoid_lines(hist, scripts, chosen + seen))

    def one_pass(fmts, n, note=""):
        report["passes"] += 1
        progress(f"Writing {n} candidates…" if not chosen else f"Picked {len(chosen)}; writing {n} more candidates…")
        if n >= 14 and len(fmts) >= 4:  # two half-size calls in parallel: about twice as fast
            halves = [fmts[0::2], fmts[1::2]]
            with ThreadPoolExecutor(2) as ex:
                outs = list(ex.map(lambda f: model(gen_prompt(f, n // 2, note)), halves))
            raw = [x for o in outs for x in json_array(o)]
        else:
            raw = json_array(model(gen_prompt(fmts, n, note)))
        ctx["allowed"] = fmts
        ok = []
        for r in raw:
            c, why = check_candidate(r, ctx)
            if why:
                report["rejected"].append({"title": clean_title((r or {}).get("title", "")), "stage": "code", "why": why})
                continue
            dup = next((o for o in ok + seen if too_similar(c, o, cat) or o["mechanic"] == c["mechanic"] and o in ok), None)
            if dup:
                report["rejected"].append({"title": c["title"], "stage": "code", "why": f"near-duplicate of “{dup['title']}” in this batch"})
                continue
            ok.append(c)
        if not ok:
            return []
        progress(f"Ranking {len(ok)} candidates…")
        for i, c in enumerate(ok):
            c["cid"] = f"c{report['passes']}_{i}"
        items = "\n".join(json.dumps({"id": c["cid"], "title": c["title"], "premise": c["premise"], "punchline": c["punchline"]},
                                     ensure_ascii=False) for c in ok)
        got = {s.get("id"): s for s in json_array(model(RANK.format(n=len(ok), items=items))) if isinstance(s, dict)}
        kept = []
        for c in ok:
            s = got.get(c["cid"])
            if not s:
                report["rejected"].append({"title": c["title"], "stage": "rank", "why": "not ranked"})
                continue
            c["rank"], c["rank_of"] = int(s.get("rank") or 99), len(ok)
            c["sense"], c["safe"], c["curiosity"] = int(s.get("sense") or 0), int(s.get("safe") or 0), int(s.get("curiosity") or 0)
            c["critique"] = str(s.get("critique", ""))
            report["ranks"][c["title"]] = {k: c[k] for k in ("rank", "rank_of", "sense", "safe", "curiosity", "critique")}
            verdict = str(s.get("verdict") or "keep").strip().lower()
            bad = REJECT_WORDS.search(c["critique"])
            why = (f"verdict “{verdict}”" if verdict != "keep" else
                   f"critique says “{bad.group(1)}”" if bad else
                   f"sense {c['sense']}" if c["sense"] < MIN_SENSE else
                   f"safe {c['safe']}" if c["safe"] < 4 else
                   f"title curiosity {c['curiosity']}" if c["curiosity"] < 3 else None)
            if why:
                report["rejected"].append({"title": c["title"], "stage": "rank", "why": f"{why}: {c['critique']}"})
                continue
            kept.append(c)
        seen.extend(ok)
        return kept

    def do_select(kept):
        log = select(kept, chosen, cat, target, stale, quotas, fixed_format, on_pick)
        for t, why in log.items():
            if why != "batch full":
                report["rejected"].append({"title": t, "stage": "select", "why": why})

    gen_fmts = [f for f in allowed if f["id"] not in stale]
    if len(gen_fmts) < target + 4:  # not enough fresh formats: stale ones are allowed, last in the preference order
        gen_fmts = allowed
    do_select(one_pass(gen_fmts, CANDIDATES if not fixed_format else 8))
    need_rb = quotas["roblox"] - sum(1 for c in chosen if c["family"] == "roblox")
    need_tr = quotas["trend"] - sum(1 for c in chosen if c["trend"])
    need_game = quotas["game"] - sum(1 for c in chosen if c["trend_type"] == "game")
    for _refill in range(2):  # up to two refill passes for what is missing
      need_rb = quotas["roblox"] - sum(1 for c in chosen if c["family"] == "roblox")
      need_tr = quotas["trend"] - sum(1 for c in chosen if c["trend"])
      need_game = quotas["game"] - sum(1 for c in chosen if c["trend_type"] == "game")
      if len(chosen) < target or need_rb > 0 or need_tr > 0 or need_game > 0:
        used_f = {c["format"] for c in chosen}
        missing = [f for f in gen_fmts if f["id"] not in used_f] if not fixed_format else allowed
        if need_rb > 0 and not fixed_format:  # Roblox quota short: this pass is Roblox-native only (stale ones too)
            missing = [f for f in allowed if f.get("family") == "roblox" and f["id"] not in used_f] or missing
        if mode == "sus" and len(missing) < 4 and not fixed_format:
            missing += [f for f in cat["formats"] if f["id"] not in used_f and f not in missing]  # sus favoured, not exclusive
        asks = []
        if need_rb > 0:
            asks.append(f"at least {need_rb + 1} Roblox-native ideas")
        if need_game > 0:
            asks.append("at least 2 ideas set INSIDE a trending game")
        elif need_tr > 0:
            asks.append(f"at least {need_tr + 1} ideas that use a trend")
        note = ("ALREADY CHOSEN (do not reuse their format, title shape, setting, mechanic, props or trend):\n" +
                "\n".join(f"- {c['title']} [{c['pattern']}, {c['setting']}, {c['mechanic']}, props: {', '.join(c['props'])}, "
                          f"{c['trend'] or 'no trend'}]" for c in chosen) +
                (f"\nThis time include {', '.join(asks)}." if asks else ""))
        if len(chosen) >= target and (need_rb > 0 or need_tr > 0 or need_game > 0):
            # quota missing in a full batch: drop the lowest-ranked plain ideas to make room
            drop = sum(max(0, x) for x in (need_rb, max(need_tr, need_game)))
            plain = sorted([c for c in chosen if c["family"] != "roblox" and not c["trend"]], key=lambda c: -c["rank"])[:drop]
            for c in plain:
                chosen.remove(c)
                report["rejected"].append({"title": c["title"], "stage": "select", "why": "made room for a quota"})
        n = min(16, max(8, (target - len(chosen)) * 3))
        do_select(one_pass(missing, n, note))
    report["chosen"] = [c["title"] for c in chosen]
    names = {f["id"]: f["name"] for f in cat["formats"]}
    pats = {p["id"]: p["name"] for p in cat["title_patterns"]}
    for c in chosen:
        c["fmt_name"] = names.get(c["format"], c["format"])
        c["pattern_name"] = pats.get(c["pattern"], c["pattern"])
    log = read_json(LOG, [])
    LOG.write_text(json.dumps((log + [report])[-20:], ensure_ascii=False, indent=1))
    return chosen, report
