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
        e = {k: it.get(k) for k in ("id", "title", "premise", "fmt", "setting", "trend", "other", "mode")}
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
- ONE clear joke, built in small visual steps; the punchline is something you SEE (a reveal shot, a reaction, an object), not a line that explains the joke
- relatable: school, siblings, parents, sleepovers, food, gaming, holidays
- 2-4 characters, one location (two at most), everything can be animated in Roblox

GOOD IDEAS (why they work)
1. "POV: you only wanted ONE cookie before dinner 🍪" (escalation). Noncha sneaks one cookie; the jar squeaks, he knocks a pan, the dog barks,
   the smoke alarm goes off. Punchline: the whole family is standing behind him in silence. Clear in one read, every step is visual.
2. "POV: your dog grounds you 💀" (role reversal). Noncha comes home late; the dog sits in dad's chair with reading glasses and points at the clock.
   Punchline: the dog takes his phone and walks off with it. A simple swap, played completely straight.
3. "POV: the lunch lady is secretly a pro gamer 🎮" (unexpected expert). Noncha keeps failing an obby; the lunch lady takes the tablet and speedruns it
   with one hand while serving food. Punchline: the whole cafeteria chants her name. Surprising, visual, no explaining.

BAD IDEAS (never like this)
1. "POV: DONT SPLASH says the floor is totally dry 💀": a GAME cannot talk. Using a trend as the speaker makes no sense.
2. "POV: The Christmas countdown says only 3 sleeps left": a countdown is not a character, and there is no joke and no punchline.
3. "POV: Dad says the thing in the Christmas tree lot is 'just a tree' 💀": the "X says Y is just Z" template. Fine once, but not as the default shape.

TRENDS THIS WEEK (name · type). Rules:
- game = a SETTING or activity Noncha is doing (he is playing it, or it is the place). NEVER a speaker, narrator or character.
- slang / meme = something a character says or does, used naturally, max once in the idea
- event = timing or context (winter break, Christmas)
- an idea uses 0 or 1 trend; aim for about a third of your ideas using a trend (only where it fits naturally), never more than half;
  never two ideas on the same trend
{trends}

FORMATS: use ONLY these format ids. {format_rule}
{formats}

TITLE SHAPES: vary them. Title starts with "POV:", ends with exactly one emoji, max {title_max} characters, no hashtags.
Spread your titles over these shapes, at most {per_pattern} titles per shape, and max 1 title with a quoted denial ("it's just…", "says … is totally …"):
{patterns}

SETTING: pick from {settings}.
MAIN OTHER CHARACTER: the most important character besides Noncha, pick from {characters}.
Use as many different settings and characters as you can.
{mode_rule}
{extra}
NEVER repeat or closely rephrase any of these earlier ideas (✗ = the user rejected it, so nothing like it at all):
{avoid}

Give {n} candidates. Return ONLY a JSON array of objects:
{{"format": format id, "trend": exact trend name from the list or "", "setting": ..., "other": main other character,
 "title": ..., "premise": one sentence situation, "punchline": the visual punchline in one sentence,
 "noncha": one short sentence on Noncha's role}}
No other text."""

SUS_MODE = """MODE: SUS. The joke is a strange, slightly "sus" moment that is never said out loud: something is off, an explanation doesn't add up,
and the last shot shows the truth. Keep it implied and ambiguous only, never sexual. It can also be spooky or gross instead of sus."""

CRITIQUE = """You are a strict comedy editor for a kids' YouTube Shorts channel (Roblox POV comedy, max 30 s, US kids and teens).
Score every idea 1-5 on:
- sense: makes sense to a 12-year-old on the FIRST read (5 = instantly clear; 1 = confusing or illogical, e.g. a game or a countdown talking)
- funny: the punchline is actually funny or surprising (not just "weird")
- visual: the joke can be SHOWN in Roblox animation, not only told in dialogue
- short: works in 30 seconds or less with 2-4 characters
- safe: kid-safe and advertiser-friendly (5 = totally fine; anything sexual, drugs, real brands, cruelty = 1)
Be harsh: an average idea is 3s, not 4s.

Ideas:
{items}

Return ONLY a JSON array: [{{"id": ..., "sense": n, "funny": n, "visual": n, "short": n, "safe": n, "reason": "one short line"}}]"""


def json_array(text):
    i, j = text.find("["), text.rfind("]")
    if i == -1 or j <= i:
        raise ValueError("Claude gave no list back")
    return json.loads(text[i:j + 1])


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


# ------------------------------------------------------------------ checks
def check_candidate(raw, ctx):
    """Normalise one model candidate; return (candidate, None) or (None, reason)."""
    cat, trends = ctx["cat"], ctx["trends"]
    if not isinstance(raw, dict) or not raw.get("title"):
        return None, "no title"
    c = {k: str(raw.get(k) or "").strip() for k in ("format", "trend", "setting", "other", "title", "premise", "punchline", "noncha")}
    c["title"] = clean_title(c["title"])
    fmt_ids = {f["id"] for f in ctx["allowed"]}
    if c["format"] not in fmt_ids:
        return None, f"format “{c['format']}” not allowed here"
    if not c["title"].startswith("POV:"):
        return None, "title does not start with POV:"
    if len(strip_emoji(c["title"])) > TITLE_MAX:
        return None, f"title longer than {TITLE_MAX} characters"
    c["setting"] = norm_setting(c["setting"], cat)
    c["other"] = norm_character(c["other"], cat)
    p = pattern_of(c["title"], cat)
    c["pattern"] = p["id"]
    c["denial"] = is_denial(c["title"])
    # trend: must be an exact trend from the list; also detect trends the model used but did not tag
    names = {t["name"].lower(): t for t in trends}
    if c["trend"] and c["trend"].lower() not in names:
        c["trend"] = ""
    text = f"{c['title']} {c['premise']}".lower()
    used = [t for n, t in names.items() if re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", text)]
    if c["trend"]:
        used = [names[c["trend"].lower()]] + [t for t in used if t["name"].lower() != c["trend"].lower()]
    if len(used) > 1:
        return None, "uses more than one trend: " + ", ".join(t["name"] for t in used)
    c["trend"] = used[0]["name"] if used else ""
    c["trend_type"] = trend_type(used[0]) if used else ""
    if c["trend"]:
        n = re.escape(c["trend"].lower())
        speaker = re.search(rf"(?<![a-z0-9]){n}(?![a-z0-9])[^.!?]{{0,20}}\b{SPEAK_VERBS}\b", text) \
            or c["other"].lower() == c["trend"].lower() or c["trend"].lower() in (raw.get("other") or "").lower()
        if speaker:
            return None, f"trend “{c['trend']}” is used as a speaker"
    for h in ctx["history"]:
        r = too_similar(c, h, cat, dismissed=bool(h.get("dismissed")))
        if r:
            return None, "history: " + r
    for s in ctx["scripts"]:
        r = too_similar(c, s, cat)
        if r:
            return None, "saved script: " + r
    return c, None


def select(cands, chosen, cat, target, max_trend, fixed_format=None):
    """Greedy by score; every constraint checked against what is already chosen."""
    log = []
    for c in sorted(cands, key=lambda x: -x["score"]):
        if len(chosen) >= target:
            log.append((c, "batch full"))
            continue
        why = None
        for k in chosen:
            if not fixed_format and k["format"] == c["format"]:
                why = "format already used"
            elif k["pattern"] == c["pattern"]:
                why = f"title pattern “{c['pattern']}” already used"
            elif c["trend"] and k["trend"] == c["trend"]:
                why = "trend already used"
            elif k["setting"] == c["setting"]:
                why = f"setting “{c['setting']}” already used"
            elif k["other"] == c["other"]:
                why = f"character “{c['other']}” already used"
            else:
                why = too_similar(c, k, cat)
            if why:
                break
        if not why and c["denial"] and any(k["denial"] for k in chosen):
            why = "second quoted-denial title"
        if not why and c["trend"] and sum(1 for k in chosen if k["trend"]) >= max_trend:
            why = "already half the batch uses a trend"
        if why:
            log.append((c, why))
        else:
            chosen.append(c)
    return log


# ------------------------------------------------------------------ pipeline
def run(model, mode, trends, extra="", scripts_dirs=(), like=None, surprise=False, target=BATCH):
    """model(prompt) -> text. Returns (ideas, report)."""
    cat = catalog()
    hist = history()
    scripts = script_entries(scripts_dirs)
    allowed = formats_for(mode, cat)
    fixed_format = None
    if like:  # "more like this": same format, everything else different
        fixed_format = like["fmt"]
        allowed = [f for f in cat["formats"] if f["id"] == fixed_format]
        target = 3
    elif surprise:  # only formats not used in the last 20 ideas
        recent = {h.get("format") for h in hist[-20:]}
        fresh = [f for f in cat["formats"] if f["id"] not in recent]
        allowed = fresh if len(fresh) >= 3 else sorted(cat["formats"], key=lambda f: max(
            [i for i, h in enumerate(hist) if h.get("format") == f["id"]] or [-1]))[:6]
        target = min(target, len(allowed))
    ctx = {"cat": cat, "trends": trends, "history": hist, "scripts": scripts, "allowed": allowed}
    max_trend = target // 2
    report = {"mode": mode, "extra": extra, "started": time.time(), "rejected": [], "scores": {}, "passes": 0}
    chosen, seen_titles = [], []

    def one_pass(fmts, n, missing_note=""):
        report["passes"] += 1
        trend_lines = "\n".join(f"- {t['name']} · {trend_type(t)}" for t in trends) or "- (no trends this week)"
        per_pattern = 1 if n <= 10 else 2
        prompt = GENERATE.format(
            trends=trend_lines,
            format_rule=("Every candidate uses this one format; make everything else different." if fixed_format else
                         f"Use every format at least once and at most {max(1, -(-n // len(fmts)))} times."),
            formats="\n".join(f"- {f['id']}: {f['name']}. {f['structure']} Example: {f['example']}" for f in fmts),
            title_max=TITLE_MAX, per_pattern=per_pattern,
            patterns="\n".join(f"- {p['name']}" for p in cat["title_patterns"] if p["id"] != "other"),
            settings=", ".join(cat["settings"]), characters=", ".join(cat["characters"]),
            mode_rule=SUS_MODE if mode == "sus" else "",
            extra=(f"Direction from the user: {extra}\n" if extra.strip() else "") + missing_note,
            avoid=avoid_lines(hist, scripts, chosen + seen_titles), n=n)
        raw = json_array(model(prompt))
        ok = []
        for r in raw:
            c, why = check_candidate(r, ctx)
            if why:
                report["rejected"].append({"title": clean_title((r or {}).get("title", "")), "stage": "code", "why": why})
                continue
            if any(too_similar(c, o, cat) for o in ok):  # near-duplicates inside this pass: keep the first
                report["rejected"].append({"title": c["title"], "stage": "code", "why": "near-duplicate in the same batch"})
                continue
            ok.append(c)
        if not ok:
            return []
        for i, c in enumerate(ok):
            c["cid"] = f"c{report['passes']}_{i}"
        items = "\n".join(json.dumps({"id": c["cid"], "title": c["title"], "premise": c["premise"], "punchline": c["punchline"]},
                                     ensure_ascii=False) for c in ok)
        scores = {s.get("id"): s for s in json_array(model(CRITIQUE.format(items=items))) if isinstance(s, dict)}
        kept = []
        for c in ok:
            s = scores.get(c["cid"])
            if not s:
                report["rejected"].append({"title": c["title"], "stage": "critique", "why": "not scored"})
                continue
            sc = {k: int(s.get(k) or 0) for k in ("sense", "funny", "visual", "short", "safe")}
            c["scores"], c["score"], c["reason"] = sc, sum(sc.values()), str(s.get("reason", ""))
            report["scores"][c["title"]] = {**sc, "total": c["score"], "reason": c["reason"]}
            if sc["sense"] < MIN_SENSE or c["score"] < MIN_TOTAL or sc["safe"] < 4:
                report["rejected"].append({"title": c["title"], "stage": "critique",
                                           "why": f"score {c['score']} (sense {sc['sense']}, safe {sc['safe']}): {c['reason']}"})
                continue
            kept.append(c)
        seen_titles.extend(ok)
        return kept

    kept = one_pass(allowed, CANDIDATES if not fixed_format else 8)
    for c, why in select(kept, chosen, cat, target, max_trend, fixed_format):
        if why != "batch full":
            report["rejected"].append({"title": c["title"], "stage": "select", "why": why})
    if len(chosen) < target:  # one refill pass for what is missing
        used_f = {c["format"] for c in chosen}
        missing = [f for f in allowed if f["id"] not in used_f] if not fixed_format else allowed
        if mode == "sus" and len(missing) < target - len(chosen) and not fixed_format:
            missing += [f for f in cat["formats"] if f["id"] not in used_f and f not in missing]  # sus favoured, not exclusive
        ctx["allowed"] = missing
        note = ("ALREADY CHOSEN (do not reuse their title shape, setting, main character or trend):\n" +
                "\n".join(f"- {c['title']} [{c['pattern']}, {c['setting']}, {c['other']}, {c['trend'] or 'no trend'}]" for c in chosen))
        need = target - len(chosen)
        kept2 = one_pass(missing, min(16, max(8, need * 3)), note)
        for c, why in select(kept2, chosen, cat, target, max_trend, fixed_format):
            if why != "batch full":
                report["rejected"].append({"title": c["title"], "stage": "select", "why": why})
    report["chosen"] = [c["title"] for c in chosen]
    names = {f["id"]: f["name"] for f in cat["formats"]}
    pats = {p["id"]: p["name"] for p in cat["title_patterns"]}
    for c in chosen:
        c["fmt_name"] = names.get(c["format"], c["format"])
        c["pattern_name"] = pats.get(c["pattern"], c["pattern"])
    log = read_json(LOG, [])
    LOG.write_text(json.dumps((log + [report])[-20:], ensure_ascii=False, indent=1))
    return chosen, report
