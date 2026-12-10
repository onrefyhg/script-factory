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
import random
import re
import threading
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
FAST_TITLE_SLACK = 15   # the fast brainstorm accepts up to 85 (a longer title only ranks lower)
SIM = 0.5               # Jaccard on content words: near-duplicate
SIM_DISMISSED = 0.35    # dismissed ideas: "never anything like this again"
SIM_PREMISE = 0.4       # premises are longer, so a lower overlap already means "same idea"
SIM_PAYOFF = 0.4        # payoff labels (3-6 words) of the last PAYOFF_BATCHES batches and saved scripts
SIM_PUNCH = 0.3         # punchline sentences
PAYOFF_BATCHES = 5
MAX_PASSES = 5          # generate + up to 4 top-up passes: a batch always ends with BATCH ideas if at all possible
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


# sus lines: words that say nothing about the mechanic ("nobody", "him") don't count as overlap
SUS_GENERIC = {"nobody", "noncha", "him", "he", "tonight", "finally", "never", "ever", "one", "go", "get", "don't", "dont", "let",
               "anyone", "everyone", "just", "out", "up", "down", "now", "again", "still", "till", "until"}
DARK_KINDS = [  # the kind of dark a sus line is about; a batch mixes them (max DARK_KIND_MAX each)
    ("a body that stopped moving", r"stop\w* moving|stopped breathing|won'?t wake|not breathing|\bbody\b|cover (?:him|it) up|lifeless|\bcold now\b"),
    ("burying", r"\bbur(?:y|ied|ies|ying)\b|\bdig(?:ging)?\b|\bgrave\b|in the ground"),
    ("deleting / gone", r"\bdelet\w*|\bgone\b|disappear\w*|\berase\w*|vanish\w*"),
    ("getting rid of him", r"get(?:ting)? rid|has to go|dispose|take care of (?:him|it)|get(?:s)? (?:him|it) out"),
    ("locked away / hidden", r"\block\w*|\bhid(?:e|den|ing)\b|\bunder\b|keep (?:him|it) in|in the (?:bag|box|basement|back)|nobody (?:finds|sees|saw|will find)"),
    ("silenced", r"\bsilent\b|\bquiet\b|\bshh\b|can'?t hear"),
    ("cooked / eaten", r"\bcook\w*|\boven\b|\beat(?:s|en|ing)?\b|\bserv\w*|\bchop\w*|\bslice\w*")]
DARK_KIND_MAX = 2


def dark_kind(line):
    return next((k for k, rx in DARK_KINDS if re.search(rx, line or "", re.I)), "")


def sus_line_of(x):
    """The overheard line of a candidate or history entry (old entries only have sus_beat: 'who (where): “line”')."""
    if x.get("sus_line"):
        return x["sus_line"]
    m = re.search(r"[“\"](.+?)[”\"]", x.get("sus_beat") or "")
    return m.group(1) if m else ""


def sus_words(line):
    return {re.sub(r"([b-df-hj-np-tv-z])\1$", r"\1", w) for w in content(line) if w not in SUS_GENERIC}


def same_sus_line(a, b):
    """Reason when two sus lines say the same thing ("He finally stopped moving" / "He stopped moving."), else None."""
    wa, wb = sus_words(a), sus_words(b)
    if not wa or not wb:
        return None
    shared = wa & wb
    if len(shared) >= 2 or len(shared) / len(wa | wb) >= 0.5:
        return f"same sus line idea ({', '.join(sorted(shared))})"
    return None


def too_similar(c, other, cat, dismissed=False):
    """Reason string if candidate c is a near-duplicate of other (a candidate or a history entry), else None."""
    th = SIM_DISMISSED if dismissed else SIM
    r = same_sus_line(sus_line_of(c), sus_line_of(other))
    if r:
        return f"{r} as “{other.get('title')}”"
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
                                    "family", "punchline", "payoff", "sus_beat", "sus_line")}
        e["format"] = e.pop("fmt")
        if not e["mode"] and it.get("format") in ("sus", "pov"):  # ideas keep the mode under "format"
            e["mode"] = it["format"]
        e["premise"] = e["premise"] or it.get("noncha", "")
        e["shown"] = it.get("created", time.time())
        e["dismissed"] = dismissed
        h.append(e)
        by_id[e["id"]] = e
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY.with_name(HISTORY.name + ".tmp")  # write + rename: never a half-written history
    tmp.write_text(json.dumps(h, ensure_ascii=False, indent=1))
    tmp.replace(HISTORY)


def script_entries(scripts_dirs):
    """Saved scripts as dedupe entries: title, premise (from the scan or idea, else description + setting), payoff."""
    meta = read_json(APP / "data" / "script_meta.json", {})
    hist = {h.get("id"): h for h in history()}
    out = []
    for d in scripts_dirs:
        for f in sorted(Path(d).glob("*.md")):
            t = f.read_text()
            m = re.search(r"^\s*Title:\s*(.+)$", t, re.M)
            if not m:
                continue
            dsc = re.search(r"^\s*Description:\s*(.+)$", t, re.M)
            st = re.search(r"^\s*Setting:\s*(.+)$", t, re.M)
            info = read_json(APP / "data" / "scans" / f"{f.stem}.json", {}).get("info") or {}
            mt = meta.get(f.stem, {})
            idea = hist.get(mt.get("idea_id")) or {}
            last = re.findall(r"^\s*Character:\s*(.+)$", t, re.M)
            cast = [n.strip() for n in re.findall(r"^[ \t]+([^:\n]+?)\s*(?:\(new\))?:.*·\s*voice:", t, re.M) if n.strip().lower() != "noncha"]
            out.append({"title": clean_title(m.group(1)), "source": "script", "id": f.stem,
                        "premise": mt.get("premise") or info.get("premise") or idea.get("premise") or
                        " ".join(x for x in (clean_title(dsc.group(1)) if dsc else "", st.group(1) if st else "") if x),
                        "payoff": mt.get("payoff") or info.get("payoff") or "", "punchline": idea.get("punchline") or (last[-1] if last else ""),
                        "format": idea.get("format"), "mechanic": idea.get("mechanic"),
                        "other": idea.get("other") or (norm_character(cast[0], catalog()) if cast else None)})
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
At least {n_roblox} candidates must use a Roblox-native format (marked "Roblox-native" above), if any are in the list.

PAYOFF: write the punchline FIRST. Then describe what it pays off:
- "payoff": 3-6 words of what the last shot shows (e.g. "Dad exposed by a badge", "class painted blue").
- "mechanic": EXACTLY one of the payoff labels listed under the chosen format (the one that matches the punchline you wrote).
Every candidate ends on a different kind of payoff. These payoffs were used recently, so do NOT end on anything like them:
{recent_payoffs}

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
{{"format": format id, "trend": exact trend name or "", "trend_role": "setting|line|timing|", "setting": ...,
 "other": main other character, "title": ..., "premise": one sentence situation,
 "situation": the situation in ONE short sentence, max 15 words (shown on the idea card),{sus_field}
 "punchline": the visual punchline in one sentence, "payoff": "3-6 words", "mechanic": payoff label of the chosen format,
 "props": ["..."], "noncha": one short sentence on Noncha's role}}
No other text."""

SUS_MODE = """MODE: SUS: a dark misunderstanding, an innocent reveal, then it turns sus again. EVERY idea starts from ONE overheard or
seen line ("sus_beat") that sounds terrible out of context (max 8 words: someone says it, a note, a message, a sign). Noncha hears or
sees it, it escalates, he acts, the reveal ("punchline") shows the innocent truth in one shot, and a last line makes it sus again.
Each format above says how it plays sus ("Sus:"). Use a different format AND a different kind of reveal for every idea.
ALWAYS DARK / EXTREME: the sus line must sound like the darkest possible thing out of context (someone "gone",
disappearing, "getting rid of him", burying, "he won't wake up", deleting, hiding evidence), said calmly by an adult.
DARK MEANS: death, someone gone, disappearing, hiding, getting rid of, burying, "he won't wake up", deleting, evidence.
NOT pain, torture or abuse: never "he screams when I touch him", "nobody can hear him scream", crying, begging, restraining or
tying someone up, someone struggling or "stop fighting", hurting someone on purpose.
Each escalation line is darker, and the re-sus ending is darker than the sus line. Mildly odd ("nobody can know I still do this")
is wrong. The truth is innocent: pets, objects, food, holidays (December!), family. HARD LIMITS: no blood, gore or violence shown,
nothing sexual, no self-harm, no real weapons on people, no harm to kids shown, nothing dangerous a kid could copy (kids in car
trunks, fridges, dryers, fire, roofs). The sus line must be
100% innocent once you know the truth, and the truth must NOT be guessable from the sus line. An idea without a sus line is wrong here.
TITLE in sus mode (this replaces TITLE SHAPES above): the natural form "POV: [who] says/whispers '[sus line]'" or
"POV: you hear '[sus line]'", quoting the sus line (or its darkest part) without the answer. E.g. "POV: Mom whispers 'he has to go
tonight' 👂", "POV: you hear 'dig deeper, he can't be found' 💬". Never "Dad tries to explain '…'" or "you finally hear '…'"."""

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
- "title_spoils": true when the TITLE gives the punchline away (e.g. "POV: you and your dad both show up as the mall mascot"
  when the joke IS that they are both the mascot), else false
- "title_clear": 1-5, 5 = a 12-year-old understands the title with no other context; 1 = it needs the premise to make sense
  (e.g. "POV: the parent-teacher meeting has switched sides", "POV: Mom tries to wake the whole back seat")
- "same_as": the title of an EARLIER item below when the idea is basically the same situation or the same joke (even with other
  words, e.g. "trade a secret for dessert" = "ask your little brother to keep a secret"), else ""
{sus_rule}
{taste}
EARLIER (saved scripts and recent ideas):
{earlier}

Ideas:
{items}

Return ONLY a JSON array with every id exactly once, best first:
[{{"id": ..., "rank": 1, "verdict": "keep", "sense": n, "safe": n, "curiosity": n, "title_spoils": false, "title_clear": n{sus_field},
  "same_as": "", "critique": "..."}}]"""

RANK_SUS = """- "sus": 1-5, this is SUS mode (always DARK): how DARK the "sus_line" sounds ON ITS OWN, out of context. 5 = sounds like
  murder, someone gone for good, burying, hiding evidence, said calmly; 3 = a bit odd or creepy; 1 = a normal sentence. Mildly odd
  ("nobody can know I still do this") is a 2. A re-sus ending that is not darker than the sus line = lower score.
- "limits": true when the idea breaks a hard limit (gore or violence SHOWN, anything sexual, self-harm, real weapons on people, harm to
  kids shown, something dangerous a kid could copy like a kid in a car trunk, fridge or dryer, fire, roofs). Dark WORDS are fine.
- "guessable": true when you can guess the innocent truth (the punchline) from the sus line alone (e.g. "we need to stuff him" at
  Thanksgiving = obviously the turkey). The reveal must surprise."""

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


def singular(w):
    """Lowercase plural strip for props: 'christmas tree' stays, 'ceiling fans' -> 'ceiling fan', 'glasses' -> 'glass'."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and re.search(r"(?:ch|sh|x|ss|z)es$", w):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not re.search(r"(?:ss|us|is|as|os)$", w):
        return w[:-1]
    return w


def prop_set(props):
    out = set()
    for p in props or []:
        w = [singular(x) for x in words(str(p)) if x not in STOP]
        if w and " ".join(w) not in GENERIC_PROPS:
            out.add(" ".join(w))
    return out


def props_overlap(a, b):
    """Two prop sets overlap when a prop matches, or a one-word prop is the head noun of the other ('blue paint' ~ 'paint').
    Two different compound props with the same head ('sleeping bag' / 'takeout bag') do not overlap."""
    for x in a:
        for y in b:
            if x == y or (x.split()[-1] == y.split()[-1] and (" " not in x or " " not in y)):
                return f"{x} ~ {y}"
    return None


# ------------------------------------------------------------------ checks
SUS_TITLE = re.compile(r"^POV:\s+(?:you\s+(?:hear|overhear)|[^'‘“\"]{1,40}?\b(?:says|said|whispers|whispered|texts|writes|wrote|asks|"
                       r"yells|screams|mutters|tells you|reads|on the phone:?|chat bubble says|note says))\b[^'‘“\"]{0,20}['‘“\"]", re.I)


def quotes_sus_line(title, sus_line=None):
    """The title has a quote ('…' or “…”) of 2+ words; with a sus line: sharing at least 2 words with it."""
    q = script_check.quoted(title)
    words = lambda t: set(re.findall(r"[a-z0-9]+", t.lower()))
    good = [x for x in q if len(words(x)) >= 2]
    return bool(good) and (not sus_line or any(len(words(x) & words(sus_line)) >= 2 for x in good))



def check_candidate(raw, ctx):
    """Normalise one model candidate; return (candidate, None) or (None, reason)."""
    cat, trends = ctx["cat"], ctx["trends"]
    if not isinstance(raw, dict) or not raw.get("title"):
        return None, "no title"
    c = {k: script_check.strip_map(str(raw.get(k) or "")).strip() for k in ("format", "trend", "trend_role", "setting", "other", "title", "premise",
                                                   "punchline", "noncha", "mechanic", "payoff", "sus_beat", "sus_line", "sus_who",
                                                   "sus_where", "resus", "situation", "hint")}
    c["escalation"] = [script_check.strip_map(str(x)).strip() for x in (raw.get("escalation") or []) if str(x).strip()][:2] \
        if isinstance(raw.get("escalation"), list) else ([str(raw["escalation"]).strip()] if raw.get("escalation") else [])
    if ctx.get("mode") == "sus" and c["sus_line"]:
        c["sus_line"] = c["sus_line"].strip(" “”\"'")
        c["sus_beat"] = f"{c['sus_who'] or 'someone'} ({c['sus_where'] or 'out of view'}): “{c['sus_line']}”"
    c["title"] = clean_title(c["title"])
    c["props"] = sorted(prop_set(raw.get("props") if isinstance(raw.get("props"), list) else []))
    fmt = {f["id"]: f for f in ctx["allowed"]}.get(c["format"])
    if not fmt:
        return None, f"format “{c['format']}” not allowed here"
    c["family"] = fmt.get("family", "")
    if not c["title"].startswith("POV:"):
        return None, "title does not start with POV:"
    title_max = TITLE_MAX + FAST_TITLE_SLACK if ctx.get("fast") else TITLE_MAX  # fast: a long title is a penalty, not a reject
    if len(strip_emoji(c["title"])) > title_max:
        return None, f"title longer than {title_max} characters"
    mech = {m.lower().strip(" ."): m for m in fmt.get("mechanics", [])}
    if c["mechanic"].lower().strip(" .") not in mech:
        if not ctx.get("fast"):  # the fast brainstorm keeps the model's own label
            return None, f"payoff label “{c['mechanic']}” does not belong to the format {fmt['id']}"
    else:
        c["mechanic"] = mech[c["mechanic"].lower().strip(" .")]
    if not c["payoff"]:
        return None, "no payoff written"
    if ctx.get("mode") == "sus":
        if not c["sus_line"]:
            return None, "sus mode: no sus line"
        if len(re.findall(r"[A-Za-z0-9'’]+", c["sus_line"])) > 8:
            return None, f"sus mode: the sus line has more than 8 words (“{c['sus_line']}”)"
        if not c["escalation"] or not c["resus"]:
            return None, "sus mode: no escalation lines or no re-sus ending"
        if not quotes_sus_line(c["title"], c["sus_line"]):
            return None, "sus mode: the title does not quote the sus line"
        if not ctx.get("fast") and not SUS_TITLE.match(c["title"]):  # fast: any title that quotes the sus line
            return None, "sus mode: the title is not “POV: [who] says/whispers '…'” or “POV: you hear '…'”"
    if not c["props"]:
        return None, "no props listed"
    if not c["situation"]:
        c["situation"] = c["premise"]
    if len(c["situation"].split()) > 18:
        return None, "situation longer than 15 words"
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
    c["pattern"] = p["id"] if ctx.get("mode") != "sus" else "sus:" + c["title"]  # sus titles share one natural form, no rotation
    c["denial"] = is_denial(c["title"])
    for h in ctx["history"]:
        r = too_similar(c, h, cat, dismissed=bool(h.get("dismissed")))
        if r:
            return None, "history: " + r
    for s in ctx["scripts"]:
        r = too_similar(c, s, cat) or (None if ctx.get("fast") else same_situation(c, s, cat))
        if r:
            return None, "saved script: " + r
    for h in ctx["recent_mech"]:
        if h.get("mechanic") == c["mechanic"]:
            return None, f"payoff “{c['mechanic']}” used recently (“{h.get('title')}”)"
    for h in ctx["recent_payoffs"]:
        r = same_payoff(c, h)
        if r:
            return None, f"payoff like “{h.get('title')}” ({r})"
    for h in ([] if ctx.get("relaxed") else ctx["recent_props"]):  # soft: relaxed on the last top-up pass
        r = props_overlap(set(c["props"]), set(h.get("props") or []))
        if r:
            return None, f"prop {r} used recently (“{h.get('title')}”)"
    return c, None


GENERIC_WORDS = {"day", "time", "first", "last", "new", "big", "little", "make", "makes", "try", "tries", "go", "goes", "minute",
                 "minutes", "way", "thing", "noncha", "everyone", "nobody", "finally", "pov", "mom", "dad", "brother", "sister", "friend",
                 "ask", "asks", "right", "come", "comes", "pop", "pops", "start", "starts", "want", "wants", "need", "keep", "look", "see"}


def same_situation(c, s, cat):
    """A saved script with the same main other character and the same key word in the title (e.g. Little Brother + secret)."""
    if not s.get("other") or c.get("other") != s["other"]:
        return None
    char_words = {w for ws in cat["characters"].values() for x in ws for w in x.split()}
    key = lambda t: content(t) - {stem(w) for w in GENERIC_WORDS | char_words}
    shared = key(c["title"] + " " + c.get("premise", "")) & key(s["title"])
    return f"same character ({s['other']}) and “{sorted(shared)[0]}” as “{s['title']}”" if shared else None


def same_payoff(c, h):
    """Reason when two ideas end on the same payoff (words of the payoff or of the punchline overlap)."""
    if c.get("payoff") and h.get("payoff"):
        j = jaccard(c["payoff"], h["payoff"])
        if j >= SIM_PAYOFF:
            return f"payoff overlaps {j:.2f}"
    if c.get("punchline") and h.get("punchline"):
        j = jaccard(c["punchline"], h["punchline"])
        if j >= SIM_PUNCH:
            return f"punchline overlaps {j:.2f}"
    return None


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
        return f"payoff “{c['mechanic']}” already used"
    r = same_payoff(c, k)
    if r:
        return f"same payoff as “{k['title']}” ({r})"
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
        progress=None, on_pick=None, script_ideas=(), taste=""):
    """model(prompt) -> text. Returns (ideas, report). progress(text) and on_pick(candidate) report as it goes."""
    from concurrent.futures import ThreadPoolExecutor
    progress = progress or (lambda *_: None)
    cat = catalog()
    hist = history()
    scripts = script_entries(scripts_dirs)
    allowed = formats_for(mode, cat)
    bs = batches(hist)
    stale = {h.get("format") for _, items in bs[-2:] for h in items}  # formats of the previous 2 batches: blocked
    last_use = {f["id"]: max([i for i, h in enumerate(hist) if h.get("format") == f["id"]] or [-1]) for f in cat["formats"]}
    fixed_format = None
    if like:  # "more like this": same format, everything else different
        fixed_format = like["fmt"]
        allowed = [f for f in cat["formats"] if f["id"] == fixed_format]
        target, stale = 3, set()
    else:
        allowed = [f for f in allowed if f["id"] not in stale]
        if surprise:  # formats not used in the last 20 ideas (else the least recently used ones)
            recent = {h.get("format") for h in hist[-20:]}
            fresh = [f for f in allowed if f["id"] not in recent]
            allowed = fresh if len(fresh) >= target + 2 else sorted(allowed, key=lambda f: last_use[f["id"]])[:target + 4]
            target = min(target, len(allowed))
    allowed = sorted(allowed, key=lambda f: last_use[f["id"]])  # least recently used first
    if not allowed:
        raise ValueError(f"no formats left for mode “{mode}” after blocking the previous 2 batches; add formats to idea_formats.json")
    recent_batches = [h for _, items in bs[-PAYOFF_BATCHES:] for h in items]
    recent_mech = [h for h in recent_batches if h.get("mechanic")] + list(script_ideas)
    recent_mech_set = {h.get("mechanic") for h in recent_mech}
    recent_payoffs = recent_batches + [x for x in scripts if x.get("payoff") or x.get("punchline")]
    recent_props = [h for _, items in bs[-3:] for h in items] + list(script_ideas)[-10:]
    ctx = {"cat": cat, "trends": trends, "history": hist, "scripts": scripts, "allowed": allowed, "mode": mode,
           "recent_mech": recent_mech, "recent_props": recent_props, "recent_payoffs": recent_payoffs}

    def recent_payoff_lines():
        out = []
        for h in recent_payoffs:
            t = h.get("payoff") or (h.get("punchline") or "")[:90]
            if t and t not in out:
                out.append(t)
        return out[-40:]
    has_game = any(trend_type(t) == "game" for t in trends)
    has_rb = any(f.get("family") == "roblox" for f in allowed)
    quotas = {"roblox": 2 if has_rb and not fixed_format else 0, "game": 1 if has_game and not fixed_format else 0,
              "trend": 2 if trends and not fixed_format else 0, "max_trend": 3}
    report = {"mode": mode, "extra": extra, "surprise": surprise, "started": time.time(), "rejected": [], "ranks": {}, "passes": 0,
              "stale_formats": sorted(stale), "allowed": [f["id"] for f in allowed]}
    chosen, seen = [], []
    used_props = sorted({p for h in recent_props for p in (h.get("props") or [])})

    def gen_prompt(fmts, n, note=""):
        trend_lines = "\n".join(f"- {t['name']} · {trend_type(t)}" for t in trends) or "- (no trends this week)"
        return GENERATE.format(
            trends=trend_lines, n=n, n_trend=max(2, round(n * 0.35)), n_game=max(1, n // 5), n_roblox=max(2, n // 4),
            format_rule=("Every candidate uses this one format; make everything else different." if fixed_format else
                         f"Use every format at least once and at most {max(1, -(-n // len(fmts)))} times; the list is in order of preference."),
            formats="\n".join(f"- {f['id']}: {f['name']}{' (Roblox-native)' if f.get('family') == 'roblox' else ''}. {f['structure']}"
                              + (f" Sus: {f['sus']}." if mode == "sus" and f.get("sus") else "")
                              + f" Example: {f['example']}\n  payoff labels: " + " | ".join(m for m in f.get("mechanics", []) if m not in recent_mech_set)
                              for f in fmts),
            recent_payoffs="\n".join(f"- {x}" for x in recent_payoff_lines()) or "(none yet)",
            sus_field=('\n "sus_line": the hook quote, max 8 words, the most suspicious line out of context (said, written or shown),'
                       '\n "sus_who": who says or writes it, "sus_where": where Noncha hears or sees it (through the door, a note on the fridge…),'
                       '\n "escalation": [1-2 lines or sounds that make it worse, each worse than the last],'
                       '\n "resus": the last 1-2 s: one line or image that makes it suspicious again after the reveal,') if mode == "sus" else
                      '\n "hint": a one-line twist hint for the idea card that makes people curious WITHOUT spoiling the punchline,',
            recent_props=", ".join(used_props) or "(none)",
            title_max=TITLE_MAX, per_pattern=1 if n <= 10 else 2,
            patterns="\n".join(f"- {p['name']}" for p in cat["title_patterns"] if p["id"] != "other"),
            settings=", ".join(cat["settings"]), cast=cast or "Noncha, his little brother, big sister, mom, dad, best friend",
            mode_rule=SUS_MODE if mode == "sus" else "", map_rule=script_check.MAP_RULE,
            extra=(f"Direction from the user: {extra}\n" if extra.strip() else "") + note + (taste + "\n" if taste else ""),
            avoid=avoid_lines(hist, scripts, chosen + seen))

    def one_pass(fmts, n, note="", relaxed=False):
        report["passes"] += 1
        progress(f"Writing {n} candidates…" if not chosen else f"Picked {len(chosen)}; writing {n} more candidates…")
        if n >= 14 and len(fmts) >= 4:  # two half-size calls in parallel: about twice as fast
            halves = [fmts[0::2], fmts[1::2]]
            with ThreadPoolExecutor(2) as ex:
                outs = list(ex.map(lambda f: model(gen_prompt(f, n // 2, note)), halves))
            raw = [x for o in outs for x in json_array(o)]
        else:
            raw = json_array(model(gen_prompt(fmts, n, note)))
        ctx["allowed"], ctx["relaxed"] = fmts, relaxed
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
        items = "\n".join(json.dumps(dict({"id": c["cid"], "title": c["title"], "premise": c["premise"]},
                                          **({"sus_line": c["sus_line"], "escalation": c["escalation"], "resus": c["resus"]}
                                             if mode == "sus" else {}), punchline=c["punchline"]),
                                     ensure_ascii=False) for c in ok)
        earlier = "\n".join([f"- {x['title']}" + (f" — {x['premise'][:110]}" if x.get("premise") else "") for x in scripts[-25:]] +
                            [f"- {h.get('title')}" for h in recent_batches[-30:]]) or "(none)"
        got = {s.get("id"): s for s in json_array(model(RANK.format(taste=(taste + "\nRank ideas like the ones the user hates "
                                                                            "low, and give them a reject verdict.") if taste else "",
            n=len(ok), items=items, earlier=earlier, sus_rule=RANK_SUS if mode == "sus" else "",
            sus_field=', "sus": n, "guessable": false, "limits": false' if mode == "sus" else ""))) if isinstance(s, dict)}
        kept = []
        for c in ok:
            s = got.get(c["cid"])
            if not s:
                report["rejected"].append({"title": c["title"], "stage": "rank", "why": "not ranked"})
                continue
            c["rank"], c["rank_of"] = int(s.get("rank") or 99), len(ok)
            c["sense"], c["safe"], c["curiosity"] = int(s.get("sense") or 0), int(s.get("safe") or 0), int(s.get("curiosity") or 0)
            c["critique"] = str(s.get("critique", ""))
            c["sus"] = int(s.get("sus") or 0) if mode == "sus" else None
            c["title_clear"] = int(s.get("title_clear") or 5)
            spoils = s.get("title_spoils") is True or str(s.get("title_spoils")).lower() == "true"
            same = str(s.get("same_as") or "").strip()
            report["ranks"][c["title"]] = {k: c[k] for k in ("rank", "rank_of", "sense", "safe", "curiosity", "sus", "title_clear", "critique")}
            verdict = str(s.get("verdict") or "keep").strip().lower()
            bad = None if relaxed else REJECT_WORDS.search(c["critique"])  # soft: relaxed on the last top-up pass
            why = (f"verdict “{verdict}”" if verdict != "keep" else
                   f"same as earlier “{same}”" if same and same.lower() not in ("none", "no", "-", "n/a") else
                   f"critique says “{bad.group(1)}”" if bad else
                   f"sense {c['sense']}" if c["sense"] < MIN_SENSE else
                   f"safe {c['safe']}" if c["safe"] < 4 else
                   f"sus {c['sus']} (the sus line isn't suspicious enough)" if mode == "sus" and c["sus"] < 4 else
                   "breaks a hard limit" if mode == "sus" and str(s.get("limits")).lower() == "true" else
                   "the reveal is guessable from the sus line" if mode == "sus" and (s.get("guessable") is True or
                                                                                    str(s.get("guessable")).lower() == "true") else
                   "the title spoils the punchline" if spoils else
                   f"title unclear without context ({c['title_clear']})" if c["title_clear"] < 4 else
                   f"title curiosity {c['curiosity']}" if c["curiosity"] < 3 and not relaxed else None)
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

    do_select(one_pass(allowed, CANDIDATES if not fixed_format else 8))
    dropped = []
    while report["passes"] < MAX_PASSES:  # top up until the batch is full and the quotas are met
        need_rb = quotas["roblox"] - sum(1 for c in chosen if c["family"] == "roblox")
        need_tr = quotas["trend"] - sum(1 for c in chosen if c["trend"])
        need_game = quotas["game"] - sum(1 for c in chosen if c["trend_type"] == "game")
        short = len(chosen) < target
        if not (short or need_rb > 0 or need_tr > 0 or need_game > 0):
            break
        last = report["passes"] == MAX_PASSES - 1
        if not short and last:
            break  # a full batch beats a quota: never end the last pass by dropping ideas
        used_f = {c["format"] for c in chosen}
        missing = [f for f in allowed if f["id"] not in used_f] if not fixed_format else allowed
        if need_rb > 0 and not fixed_format:  # Roblox quota short: this pass is Roblox-native only
            missing = [f for f in missing if f.get("family") == "roblox"] or missing
        if not missing:
            break
        asks = []
        if need_rb > 0:
            asks.append(f"at least {need_rb + 1} Roblox-native ideas")
        if need_game > 0:
            asks.append("at least 2 ideas set INSIDE a trending game")
        elif need_tr > 0:
            asks.append(f"at least {need_tr + 1} ideas that use a trend")
        note = ("ALREADY CHOSEN (do not reuse their format, title shape, setting, payoff, props or trend):\n" +
                "\n".join(f"- {c['title']} [{c['pattern']}, {c['setting']}, payoff: {c['payoff']}, props: {', '.join(c['props'])}, "
                          f"{c['trend'] or 'no trend'}]" for c in chosen) +
                (f"\nThis time include {', '.join(asks)}." if asks else ""))
        if not short:
            # quota missing in a full batch: drop the lowest-ranked plain ideas to make room (put back if nothing better comes)
            drop = sum(max(0, x) for x in (need_rb, max(need_tr, need_game)))
            plain = sorted([c for c in chosen if c["family"] != "roblox" and not c["trend"]], key=lambda c: -c["rank"])[:drop]
            for c in plain:
                chosen.remove(c)
                dropped.append(c)
                report["rejected"].append({"title": c["title"], "stage": "select", "why": "made room for a quota"})
        n = min(16, max(8, (target - len(chosen)) * 3))
        do_select(one_pass(missing, n, note, relaxed=last))
        for c in list(dropped):  # nothing better came: the dropped ideas go back in
            if len(chosen) < target:
                do_select([c])
                if c in chosen:
                    dropped.remove(c)
    report["chosen"] = [c["title"] for c in chosen]
    names = {f["id"]: f["name"] for f in cat["formats"]}
    pats = {p["id"]: p["name"] for p in cat["title_patterns"]}
    for c in chosen:
        c["fmt_name"] = names.get(c["format"], c["format"])
        c["pattern_name"] = pats.get(c["pattern"], c["pattern"])
    log = read_json(LOG, [])
    LOG.write_text(json.dumps((log + [report])[-20:], ensure_ascii=False, indent=1))
    return chosen, report


# ------------------------------------------------------------------ fast brainstorm (one call per round, code filters only)
# The page shows exactly FAST_TARGET ideas. Every idea on screen differs from the others on: format, mechanic (near-identical
# labels count as one), setting, who says the sus line, the sus line's key words, its "him/her/them" and its kind of dark.
FAST_TARGET = 6
FAST_CANDIDATES = 14     # one call asks for this many and the 6 most different are picked in code
FAST_SINGLE = 6          # candidates for one ↻
FAST_TOPUP_CALLS = 2     # when fewer than the target survive: this many extra calls, run in parallel (one round only)
HISTORY_WINDOW = 50      # the sus line must not reuse a key phrase of the last 50 ideas or of any saved script title
MECH_FILLER = {"real", "actual", "actually", "even", "turn", "whole", "kind", "sort", "simply", "total", "totally", "true", "truth",
               "secret", "secretly", "turned", "it'", "ju"}
# verbs and words that say nothing about the dark idea: two lines on one screen may share these
BATCH_NEUTRAL = {"keep", "make", "need", "want", "look", "take", "come", "back", "know", "tell", "see", "quick", "okay", "wait", "day",
                 "night", "last", "first", "little", "big", "time", "can", "will", "won't", "put", "goe", "leave", "stay", "we", "us"}
TARGETS = [("him", r"\b(?:him|he|his|he's|he'll|himself)\b"), ("her", r"\b(?:her|she|she's|she'll|herself)\b"),
           ("them", r"\b(?:them|they|their|they're|themselves)\b")]

FAST = """You brainstorm YouTube Shorts for "Noncha": Roblox-style 3D animated POV comedy, 10-20 seconds, vertical. Audience: kids
and teens in the US (8-15); adults watch too. Kid-safe and advertiser-friendly. Every idea must make sense to a 12-year-old on the
first read of the title. Noncha is a boy (he/him), a cocky teen in a blue UwU puffer with black sunglasses on his head.

{mode_rule}
{map_rule}

CAST (use these; a new role only when the place needs one, e.g. a store worker or a teacher, never Mom/Dad in a job that isn't theirs):
{cast}

TRENDS THIS WEEK (optional, max 1 per idea; a game is the SETTING, never a speaker):
{trends}

FORMATS: use only these ids.
{formats}

EVERY IDEA IS DIFFERENT FROM EVERY OTHER IDEA (and from the ones already on screen) ON ALL OF THESE:
- format, and the kind of reveal ("mechanic"): never two reveals that mean the same ("the reason is dumb" = "the real reason is dumb")
- setting
- who says or writes the sus line (Mom, Dad, Big Sister, Little Brother, Best Friend, a note, a new role…)
- the sus line's key words: never two lines with the same dark word or phrase ("stopped moving", "bury", "gone", "silent"…)
- who the sus line is about: at most ONE line about "him", one about "her", one about "them"; the others are about a name
  ("your brother", "Grandpa", "the twins"), "it", "you", or an object
- the kind of dark: a body that stopped moving, burying, deleting / someone gone, getting rid of someone, locked away / hidden,
  silencing, cooking / eating, or another dark idea. One of each kind per batch.
Stay as dark as the mode says: variety means other mechanics, other people and other dark ideas, never softer lines.
At least 2 ideas use a Roblox-native format if any are listed.

TITLE: max 70 characters, "POV: [who] says/whispers '[the sus line or its darkest part]' [one emoji]" or "POV: you hear '…' [emoji]".
NEVER use these words (the idea is thrown away): in the oven / fridge / freezer / trunk / dryer, stopped breathing, scream, cry,
hurt, blood, tie up / tie down, knife, fire. Dark comes from the WORDS (gone, buried, deleted, won't wake up), never from pain.
NEVER reuse or rephrase an example line from these instructions: every sus line is new.
KEEP EVERY FIELD SHORT: situation max 12 words, 1-2 escalation lines of max 6 words, punchline and resus one short sentence.

{variety}
{extra}
NEVER repeat or rephrase these earlier ideas (✗ = the user rejected it: nothing like it at all):
{avoid}

Write {n} ideas, each one as different as possible from the others. Output ONE JSON object per line (JSON Lines), nothing else: no list brackets, no numbering, no blank lines.
Each line: {{"format": id, "trend": exact trend name or "", "setting": short place, "other": main other character,
"title": "POV: …", "situation": max 15 words, "sus_who": who says it, "sus_where": where Noncha hears/sees it,
"sus_line": max 8 words, "escalation": ["…", "…"], "punchline": the innocent reveal in one shot, "resus": the last 1-2 s,
"payoff": "3-6 words", "mechanic": one payoff label of the format, "props": ["1-3 nouns"], "noncha": what Noncha does}}"""


def core_words(line):
    """The words of a sus line that carry its meaning, in order: stemmed, without filler or 'him/nobody/tonight'."""
    out = []
    for w in words(line):
        if w in STOP or len(w) < 2:
            continue
        st = stem(w)
        if st in SUS_GENERIC:
            continue
        out.append(re.sub(r"([b-df-hj-np-tv-z])\1$", r"\1", st))
    return out


BATCH_NEUTRAL = {x for w in BATCH_NEUTRAL for x in core_words(w)} | BATCH_NEUTRAL  # same spelling as core_words ("will" -> "wil")


def phrases(line):
    """Two-word key phrases of a sus line ('stop mov', 'bury frost')."""
    w = core_words(line)
    return {f"{a} {b}" for a, b in zip(w, w[1:])}


def mech_key(m):
    return frozenset(w for w in content(m) if w not in MECH_FILLER)


def same_mechanic(a, b):
    """Near-identical payoff labels ('the reason is dumb' / 'the real reason is dumb') count as one."""
    a, b = (a or "").strip(" .").lower(), (b or "").strip(" .").lower()
    if not a or not b:
        return False
    ka, kb = mech_key(a), mech_key(b)
    if not ka or not kb:
        return a == b
    return ka == kb or (min(len(ka), len(kb)) >= 2 and (ka <= kb or kb <= ka)) or len(ka & kb) / len(ka | kb) >= 0.6


# what a reveal is about: two reveals on one screen never share a topic ("the plan was about a pet" ~ "the secret was about a pet")
REVEAL_TOPICS = [
    ("a pet / animal", r"\bpets?\b|animal|\bdog|puppy|\bcat\b|kitten|hamster|goldfish|\bfish\b|bird|parrot|turtle|tortoise|rabbit|bunny|"
                       r"snail|lizard|frog|guinea pig|\bant\b|\bants\b|\bbugs?\b|spider"),
    ("a surprise / present", r"surprise|present|\bgifts?\b|birthday|party"),
    ("food / a recipe", r"recipe|\bfood|dinner|\bcake|cook|bak(?:e|ing)|turkey|cookie|dishes|stew|soup|pizza|snack|sandwich"),
    ("a toy / costume", r"\btoys?\b|costume|\bhat\b|plush|\bdoll|action figure|teddy"),
    ("school / a show", r"school|project|homework|\bplay\b|rehears|\bsong\b|\bclass\b|show and tell"),
    ("a game", r"\bgames?\b|player|server|roblox|\bavatar"),
    ("a plant / garden", r"\bplants?\b|garden|flower|seed|\btree\b|bulb"),
    ("decorations / holiday", r"decoration|ornament|christmas|snowman|halloween|lights"),
]


def reveal_topic(c):
    t = f"{c.get('mechanic') or ''} {c.get('payoff') or ''}"
    return next((k for k, rx in REVEAL_TOPICS if re.search(rx, t, re.I)), "")


def targets(line):
    return {k for k, rx in TARGETS if re.search(rx, line or "", re.I)}


def speaker(c, cat):
    who = norm_character(re.sub(r"[,(].*$", "", c.get("sus_who") or ""), cat)
    return "" if who in ("?", "someone", "") else who


def batch_conflict(c, k, cat):
    """Reason two ideas on one screen are too alike, else None."""
    if c.get("format") and c["format"] == k.get("format"):
        return f"same format as “{k['title']}”"
    if same_mechanic(c.get("mechanic"), k.get("mechanic")):
        return f"same kind of reveal (“{c.get('mechanic')}” ~ “{k.get('mechanic')}”) as “{k['title']}”"
    if reveal_topic(c) and reveal_topic(c) == reveal_topic(k):
        return f"second reveal about {reveal_topic(c)} (“{k['title']}”)"
    if c.get("setting") not in ("", "?") and c.get("setting") == k.get("setting"):
        return f"same setting “{c['setting']}” as “{k['title']}”"
    sa, sb = speaker(c, cat), speaker(k, cat)
    if sa and sa == sb:
        return f"same speaker ({sa}) as “{k['title']}”"
    la, lb = sus_line_of(c), sus_line_of(k)
    shared = (set(core_words(la)) & set(core_words(lb))) - BATCH_NEUTRAL
    if shared:
        return f"sus line shares “{', '.join(sorted(shared))}” with “{k['title']}”"
    tg = targets(la) & targets(lb)
    if tg:
        return f"second sus line about “{sorted(tg)[0]}” (“{k['title']}”)"
    if dark_kind(la) and dark_kind(la) == dark_kind(lb):
        return f"same kind of dark ({dark_kind(la)}) as “{k['title']}”"
    return too_similar(c, k, cat) or (f"same payoff as “{k['title']}”" if same_payoff(c, k) else None)


def echoes(c, hist, scripts):
    """The sus line reuses a key phrase of the last HISTORY_WINDOW ideas or of a saved script's title."""
    line = sus_line_of(c)
    mine = phrases(line)
    for h in hist[-HISTORY_WINDOW:]:
        old = sus_line_of(h) or " ".join(quotes(h.get("title", "")))
        p = mine & phrases(old)
        if p or same_sus_line(line, old):
            return f"history: sus line like “{h.get('title')}”" + (f" (“{sorted(p)[0]}”)" if p else "")
    for s in scripts:
        q = " ".join(quotes(s.get("title", "")))
        p = mine & phrases(q)
        if q and (p or same_sus_line(line, q)):
            return f"saved script: sus line like “{s['title']}”"
    return None


UI_EXAMPLES = ["he won't wake up till spring", "it's about the garden tortoise"]  # old page placeholders (the model copied one)
# example sus lines the brainstorm prompt shows (SUS_MODE / FAST); example_lines() checks they are still in the prompt text
PROMPT_EXAMPLES = ["he won't wake up", "getting rid of him", "he has to go tonight", "dig deeper, he can't be found",
                   "nobody can know I still do this", "he screams when I touch him", "nobody can hear him scream"]


def example_lines():
    text = (FAST + SUS_MODE).lower().replace("\n", " ")
    return UI_EXAMPLES + [x for x in PROMPT_EXAMPLES if x.lower() in text]


def copies_example(line):
    """A sus line too close to an example line of the prompt or the page is a copy, not an idea."""
    mine = set(words(line))
    for ex in EXAMPLES:
        ew = set(words(ex))
        if same_sus_line(line, ex) or phrases(line) & phrases(ex) or (len(ew) >= 3 and len(mine & ew) / len(ew) >= 0.75):
            return f"copies the example line “{ex}”"
    return None


def as_entry(x):
    """An idea from ideas.json as a candidate-shaped dict (its format id is under 'fmt')."""
    return dict(x, format=x.get("fmt") or x.get("format"))


def penalty(c, others, ctx, cat):
    """Soft differences, lower is better: what makes an idea less fresh next to the others (and the recent batches)."""
    pen, why = 0, []
    for k in others:
        if targets(sus_line_of(c)) & targets(sus_line_of(k)):
            pen += 3; why.append("same him/her/them")
        if dark_kind(sus_line_of(c)) and dark_kind(sus_line_of(c)) == dark_kind(sus_line_of(k)):
            pen += 2; why.append("same kind of dark")
        if same_payoff(c, k):
            pen += 2; why.append("similar payoff")
        if c.get("trend") and c["trend"] == k.get("trend"):
            pen += 1; why.append("same trend")
    if any(h.get("mechanic") and same_mechanic(h["mechanic"], c.get("mechanic")) for h in ctx["recent_mech"]):
        pen += 2; why.append("reveal used in the last batches")
    if any(props_overlap(set(c["props"]), set(h.get("props") or [])) for h in ctx["recent_props"]):
        pen += 1; why.append("prop used recently")
    if len(strip_emoji(c["title"])) > TITLE_MAX:
        pen += 1; why.append("long title")
    return pen, why


def hard_conflict(c, k, cat):
    """Two ideas that can never share a screen: same format, reveal, setting, speaker or sus-line key words, or near-copies."""
    if c.get("format") and c["format"] == k.get("format"):
        return f"same format as “{k['title']}”"
    if same_mechanic(c.get("mechanic"), k.get("mechanic")) or (reveal_topic(c) and reveal_topic(c) == reveal_topic(k)):
        return f"same kind of reveal as “{k['title']}”"
    if c.get("setting") not in ("", "?") and c.get("setting") == k.get("setting"):
        return f"same setting “{c['setting']}” as “{k['title']}”"
    sa = speaker(c, cat)
    if sa and sa == speaker(k, cat):
        return f"same speaker ({sa}) as “{k['title']}”"
    shared = (set(core_words(sus_line_of(c))) & set(core_words(sus_line_of(k)))) - BATCH_NEUTRAL
    if shared:
        return f"sus line shares “{', '.join(sorted(shared))}” with “{k['title']}”"
    return too_similar(c, k, cat)


def pick_most_different(pool, keep, target, ctx, cat):
    """Greedy: each step takes the candidate with no hard conflict and the lowest penalty next to what is already on screen.
    Returns (chosen, {title: why not})."""
    chosen, why_not = [], {}
    left = list(pool)
    while len(chosen) < target and left:
        best = None
        for c in left:
            hc = next((r for r in (hard_conflict(c, k, cat) for k in keep + chosen) if r), None)
            if hc:
                why_not[c["title"]] = hc
                continue
            pen, why = penalty(c, keep + chosen, ctx, cat)
            if best is None or pen < best[0]:
                best = (pen, why, c)
        if not best:
            break
        chosen.append(best[2])
        left.remove(best[2])
        why_not.pop(best[2]["title"], None)
        best[2]["penalty"] = {"score": best[0], "why": best[1]}
    for c in left:
        why_not.setdefault(c["title"], "less different than the ideas picked" +
                           (f" ({', '.join(sorted(set(penalty(c, keep + chosen, ctx, cat)[1])))})" if penalty(c, keep + chosen, ctx, cat)[1] else ""))
    return chosen, why_not


def fast_run(stream, trends, extra="", scripts_dirs=(), cast="", taste="", variety="", on_pick=None, target=FAST_TARGET,
             banned=None, keep=(), progress=None):
    """stream(prompt, on_line) -> full text. ONE call for FAST_CANDIDATES (or FAST_SINGLE for one ↻), filtered in code, then the
    `target` most different are picked. Only when fewer survive: FAST_TOPUP_CALLS more calls IN PARALLEL, then pick again.
    keep = ideas that stay on screen (the new ones must differ from them). on_pick(candidate) for every idea picked.
    progress(n) after every candidate line that arrives. Everything (candidates, rejects and why, timings) goes to the log."""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()
    cat = catalog()
    hist = history()
    scripts = script_entries(scripts_dirs)
    keep = [as_entry(k) for k in keep]
    allowed = formats_for("sus", cat)
    bs = batches(hist)
    stale = {h.get("format") for _, items in bs[-2:] for h in items}  # rotation: formats of the last 2 batches rest
    used_f = {k["format"] for k in keep}
    fresh = [f for f in allowed if f["id"] not in stale and f["id"] not in used_f]
    allowed = fresh if len(fresh) >= target + 2 else [f for f in allowed if f["id"] not in used_f] or allowed
    random.shuffle(allowed)
    recent_batches = [h for _, items in bs[-PAYOFF_BATCHES:] for h in items]
    ctx = {"cat": cat, "trends": trends, "history": hist, "scripts": scripts, "allowed": allowed, "mode": "sus",
           "recent_mech": [], "recent_props": [h for _, items in bs[-2:] for h in items],
           "recent_payoffs": recent_batches[-30:], "relaxed": True, "fast": True}
    soft = {"recent_mech": [h for _, items in bs[-2:] for h in items if h.get("mechanic")], "recent_props": ctx["recent_props"]}
    lock = threading.Lock()
    pool, rejected, candidates, calls = [], [], [], []

    def prompt(n, note=""):
        return FAST.format(
            mode_rule=SUS_MODE, map_rule=script_check.MAP_RULE, cast=cast or "Noncha, Mom, Dad, Big Sister, Little Brother, Best Friend",
            trends="\n".join(f"- {t['name']} · {trend_type(t)}" for t in trends) or "- (none)",
            formats="\n".join(f"- {f['id']}{' (Roblox-native)' if f.get('family') == 'roblox' else ''}: {f.get('sus') or f['structure']}"
                              f" | payoff labels: " + " | ".join(f.get("mechanics", [])) for f in allowed),
            variety=variety, n=n,
            extra=(f"DIRECTION FROM THE USER (every idea follows it): {extra.strip()}\n" if extra.strip() else "")
                  + (taste + "\n" if taste else "") + note,
            avoid="\n".join(f"- {'✗ ' if h.get('dismissed') else ''}{h.get('title', '')}" for h in hist[-HISTORY_WINDOW:]) +
                  "".join(f"\n- {s['title']}" for s in scripts))

    def on_line(line):
        line = line.strip().strip(",")
        if not line.startswith("{"):
            return
        try:
            raw = json.loads(line, strict=False)
        except ValueError:
            return
        if not isinstance(raw, dict):
            return
        raw.setdefault("premise", raw.get("situation", ""))
        with lock:
            candidates.append(clean_title(str(raw.get("title", ""))))
            if progress:
                progress(len(candidates))
            c, why = check_candidate(raw, ctx)
            if not why and banned:
                why = banned(" ".join(str(raw.get(k) or "") for k in ("title", "situation", "sus_line", "escalation", "punchline", "resus")))
            if not why:
                why = copies_example(c["sus_line"]) or echoes(c, hist, scripts)
            if not why:
                dup = next((o for o in pool if same_sus_line(c["sus_line"], o["sus_line"]) or too_similar(c, o, cat)), None)
                why = f"near-copy of “{dup['title']}” in this batch" if dup else None
            if why:
                rejected.append({"title": clean_title(str(raw.get("title", ""))), "stage": "check", "why": why})
            else:
                pool.append(c)

    def call(n, note=""):
        t = time.time()
        try:
            stream(prompt(n, note), on_line)
            calls.append({"asked": n, "seconds": round(time.time() - t, 1)})
        except Exception as e:  # noqa: BLE001
            calls.append({"asked": n, "seconds": round(time.time() - t, 1), "error": str(e)[:160]})

    ctx.update(soft)
    call(FAST_CANDIDATES if target > 1 else FAST_SINGLE)
    chosen, why_not = pick_most_different(pool, keep, target, ctx, cat)
    if len(chosen) < target:  # top-up: a few calls at once, never one after the other
        on_screen = keep + chosen
        note = ("ALREADY ON SCREEN (every new idea differs from ALL of these on format, reveal, setting, speaker, the sus line's "
                "words, him/her/them and the kind of dark):\n" +
                "\n".join(f"- {c['title']} [{c.get('format')}, reveal: {c.get('mechanic')}, {c.get('setting')}, "
                          f"said by {speaker(c, cat) or c.get('sus_who') or '?'}, dark: {dark_kind(sus_line_of(c)) or 'other'}]"
                          for c in on_screen)) if on_screen else ""
        n = min(FAST_CANDIDATES, max(5, (target - len(chosen)) * 3))
        with ThreadPoolExecutor(FAST_TOPUP_CALLS) as ex:
            list(ex.map(lambda _: call(n, note), range(FAST_TOPUP_CALLS)))
        more, why_more = pick_most_different([c for c in pool if c not in chosen], keep + chosen, target - len(chosen), ctx, cat)
        chosen += more
        why_not = {t: w for t, w in {**why_not, **why_more}.items() if t not in {c["title"] for c in chosen}}
    rejected += [{"title": t, "stage": "pick", "why": w} for t, w in why_not.items()]
    names = {f["id"]: f["name"] for f in cat["formats"]}
    for c in chosen:
        c["fmt_name"] = names.get(c["format"], c["format"])
        c["rank"], c["rank_of"], c["curiosity"], c["critique"] = chosen.index(c) + 1, target, 0, ""
        if on_pick:
            on_pick(c)
    report = {"mode": "sus", "fast": True, "extra": extra, "started": t0, "seconds": round(time.time() - t0, 1), "target": target,
              "calls": calls, "candidates": candidates, "passed_checks": len(pool), "kept": [k.get("title") for k in keep],
              "chosen": [c["title"] for c in chosen], "rejected": rejected}
    log = read_json(LOG, [])
    LOG.write_text(json.dumps((log + [report])[-20:], ensure_ascii=False, indent=1))
    if not pool and calls and all(x.get("error") for x in calls):  # logged first, so a failed brainstorm shows up too
        raise RuntimeError(calls[0]["error"])
    return chosen, report


EXAMPLES = example_lines()
