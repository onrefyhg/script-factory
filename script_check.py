"""Checks a script in the house format and returns human-readable warnings.

Used by server.py after every generate/change. No model calls here: only the text and the SFX library.
"""
import json
import re
import unicodedata

WORDS_PER_SEC = 2.5
RULES_VERSION = 9  # bump when a check changes: stored scans of an older version are rechecked (code rows) on the next load
MAX_SECONDS = 22  # hard maximum; aim for 10-18 s
MIN_SCENES, MAX_SCENES = 4, 8
HASHTAGS = "#roblox #robloxanimation"
TOL = 0.05  # seconds of slack for float timings

SCENE = re.compile(r"^Scene\s+(\d+)\b.*$", re.M)
TIME = re.compile(r"^\s*Time:\s*([\d.]+)\s*[-–]\s*([\d.]+)\s*s?", re.M)
DIALOGUE = re.compile(r"^\s*Dialogue(?:\s*\(([^)]*)\))?\s*:\s*(.*)$", re.M)
SFX_ID = re.compile(r"\b((?:meme|sfx)_[a-z0-9_]+)\b")
CUE = re.compile(r'^\s*\{.*"sfx"\s*:.*\}\s*$')
# a pause the scene describes: "1s pause", "pause of 0.8 s", "one second of silence"
NUMBER_WORDS = {"half a": 0.5, "a": 1, "one": 1, "two": 2, "three": 3}
# never across a line break: "Time: 0.0-2.0s" followed by a "Beat:" line is not a pause
PAUSE = re.compile(r"(?:(\d+(?:\.\d+)?)|(half a|one|two|three|a))[ \t]*(?:-[ \t]*)?(?:s|sec|secs|second|seconds)\b[ \t]*(?:of[ \t]+)?(?:pause|silence|beat)"
                   r"|(?:pause|silence)[^\d\n]{0,12}?(\d+(?:\.\d+)?)[ \t]*(?:s|sec|second)", re.I)


MAP = "Brookhaven"  # the map is ALWAYS Brookhaven: implied, never written
MAP_RULE = (f"MAP: every video plays in the Roblox map {MAP}. It is implied: NEVER write the word \"{MAP}\" anywhere. "
            "The Setting only describes the place inside the map, e.g. \"backyard barbecue, sunny afternoon, big black grill\".")
_MAP_IN = re.compile(rf"[ \t]*,?[ \t]*\b(?:in|at|on|inside|around|across|of)[ \t]+(?:the[ \t]+)?{MAP}(?:'s|’s)?(?:[ \t]+(?:map|town|city))?\b", re.I)
_MAP = re.compile(rf"\b{MAP}(?:'s|’s)?(?:[ \t]+(?:map|town|city))?[ \t]*[,:-]?[ \t]*", re.I)


def strip_map(text):
    """Removes the map name from generated text ("Brookhaven house bedroom" -> "house bedroom")."""
    if not text or MAP.lower() not in text.lower():
        return text
    text = _MAP_IN.sub("", text)
    text = _MAP.sub("", text)
    return re.sub(r"(:[ \t]*)([a-z])", lambda m: m.group(1) + m.group(2), re.sub(r"[ \t]{2,}", " ", text))


def is_emoji(ch):
    return ch and (unicodedata.category(ch[0]) == "So" or ord(ch[0]) >= 0x1F000)


def ends_with_one_emoji(text):
    """Text ends with '<one emoji> #roblox #robloxanimation'."""
    if not text.endswith(" " + HASHTAGS):
        return False
    body = text[: -len(HASHTAGS)].rstrip()
    body = body.rstrip("️‍")
    if not body or not is_emoji(body[-1]):
        return False
    before = body[:-1].rstrip("️‍")
    return not (before and is_emoji(before[-1]))  # exactly one emoji


def field(text, name):
    m = re.search(rf"^\s*{name}:\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else None


def cast_names(text):
    m = re.search(r"^Cast:\s*\n((?:[ \t]+.+\n?)+)", text, re.M)
    if not m:
        return []
    names = []
    for line in m.group(1).splitlines():
        n = re.sub(r"\s*\(new\)\s*$", "", line.strip().split(":", 1)[0].strip(), flags=re.I)
        if n:
            names.append(n)
    return names


def scenes(text):
    """[{n, title, start, end, dialogue: [(speaker, words)], sounds: [...], body}]"""
    marks = list(SCENE.finditer(text))
    out = []
    for i, m in enumerate(marks):
        end_at = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end_at]
        audio = body.find("🔊")
        if audio != -1:
            body = body[:audio]
        t = TIME.search(body)
        dia = []
        for d in DIALOGUE.finditer(body):
            line = d.group(2).strip()
            if not line or line.lower().startswith("(none"):
                continue
            spoken = re.sub(r"\([^)]*\)", " ", line)  # stage directions in brackets are not spoken
            dia.append(((d.group(1) or "").strip(), len(re.findall(r"[A-Za-z0-9'’]+", spoken))))
        sound_line = re.search(r"^\s*Sound:\s*(.*)$", body, re.M)
        out.append({
            "n": int(m.group(1)), "start": float(t.group(1)) if t else None, "end": float(t.group(2)) if t else None,
            "dialogue": dia, "sounds": SFX_ID.findall(sound_line.group(1)) if sound_line else [], "body": body,
        })
    return out


def pause_seconds(body):
    total = 0.0
    for m in PAUSE.finditer(body):
        if m.group(1):
            total += float(m.group(1))
        elif m.group(2):
            total += NUMBER_WORDS[m.group(2).lower()]
        elif m.group(3):
            total += float(m.group(3))
    return total


def cues(text):
    out = []
    for line in text.splitlines():
        if CUE.match(line):
            try:
                out.append(json.loads(line.strip()))
            except Exception:
                pass
    return out


def check(text, library_ids):
    """Returns (warnings, dialogue_problems). dialogue_problems is the subset a repair pass should fix."""
    w, fit = [], []
    ids = set(library_ids)
    sc = scenes(text)

    # length + continuity
    timed = [s for s in sc if s["start"] is not None]
    if len(timed) < len(sc):
        w.append("Scenes without a Time line: " + ", ".join(str(s["n"]) for s in sc if s["start"] is None))
    length = timed[-1]["end"] if timed else None
    if length is not None and length > MAX_SECONDS + TOL:
        w.append(f"Video is {length:g}s long; the maximum is {MAX_SECONDS}s")
    if timed and abs(timed[0]["start"]) > TOL:
        w.append(f"Scene {timed[0]['n']} starts at {timed[0]['start']:g}s instead of 0")
    for a, b in zip(timed, timed[1:]):
        if b["start"] > a["end"] + TOL:
            w.append(f"Gap between scene {a['n']} and {b['n']} ({a['end']:g}s → {b['start']:g}s)")
        elif b["start"] < a["end"] - TOL:
            w.append(f"Scene {b['n']} overlaps scene {a['n']} ({b['start']:g}s < {a['end']:g}s)")
    for s in timed:
        if s["end"] <= s["start"]:
            w.append(f"Scene {s['n']} has no length ({s['start']:g}-{s['end']:g}s)")

    # the stated length is the real length
    stated = re.search(r"^\s*(?:Maximum )?[Vv]ideo length:\s*([\d.]+)", text, re.M)
    if stated and length is not None and abs(float(stated.group(1)) - length) > 0.5:
        w.append(f"Video length says {float(stated.group(1)):g}s but the scenes end at {length:g}s")

    # scene count
    if not (MIN_SCENES <= len(sc) <= MAX_SCENES):
        w.append(f"{len(sc)} scenes; it should be {MIN_SCENES} to {MAX_SCENES}")

    # dialogue fits the scene
    for s in timed:
        words = sum(n for _, n in s["dialogue"])
        if not words:
            continue
        need = words / WORDS_PER_SEC + pause_seconds(s["body"])
        have = s["end"] - s["start"]
        if need > have + 0.2:
            msg = f"Scene {s['n']}: {words} words need ~{need:.1f}s but the scene is {have:.1f}s"
            w.append(msg)
            fit.append(msg)

    # speakers are in the cast
    cast = cast_names(text)
    if not cast:
        w.append("No Cast block in the Short Overview")
    lower = {c.lower() for c in cast}
    for s in sc:
        for spk, _ in s["dialogue"]:
            if not spk:
                w.append(f"Scene {s['n']}: a Dialogue line has no speaker, write “Dialogue (Name): …”")
            elif lower and spk.lower() not in lower:
                w.append(f"Scene {s['n']}: speaker “{spk}” is not in the Cast")

    # title + description
    title = field(text, "Title")
    if not title:
        w.append("No Title line")
    else:
        if not title.startswith("POV:"):
            w.append("Title does not start with “POV:”")
        if not ends_with_one_emoji(title):
            w.append(f"Title must end with one emoji + “{HASHTAGS}”")
        if len(title) > 100:
            w.append(f"Title is {len(title)} characters (max 100)")
    desc = field(text, "Description")
    if not desc:
        w.append("No Description line")
    else:
        if desc.startswith("POV:"):
            w.append("Description starts with “POV:”")
        if not ends_with_one_emoji(desc):
            w.append(f"Description must end with one emoji + “{HASHTAGS}”")

    # sounds exist + audio track inside the video
    unknown = sorted({x for s in sc for x in s["sounds"] if x not in ids})
    if unknown:
        w.append("Sound lines use ids that are not in the library: " + ", ".join(unknown))
    cl = cues(text)
    bad = sorted({str(c.get("sfx")) for c in cl if c.get("sfx") not in ids})
    if bad:
        w.append("Audio track uses ids that are not in the library: " + ", ".join(bad))
    if length is not None:
        late = [c for c in cl if not (0 <= float(c.get("t", 0)) <= length)]
        if late:
            w.append("Audio cues outside the video (0-%gs): " % length + ", ".join(f"{c.get('sfx')} @ {c.get('t')}s" for c in late))
    if not cl:
        w.append("No 🔊 Audio track block")
    if re.search(rf"\b{MAP}\b", text, re.I):
        w.append(f"Mentions “{MAP}” (the map is implied, never written)")
    return w, fit


def _line(body, key):
    m = re.search(rf"^\s*{key}:\s*(.*)$", body, re.M)
    return m.group(1).strip() if m else ""


def export(text):
    """Parse a script into the JSON the Roblox Studio engine reads. Raises ValueError with a list of problems."""
    problems = []
    cast = []
    m = re.search(r"^Cast:\s*\n((?:[ \t]+.+\n?)+)", text, re.M)
    for line in (m.group(1).splitlines() if m else []):
        name, _, rest = line.strip().partition(":")
        look, _, voice = rest.partition("· voice:")
        new = bool(re.search(r"\(new\)", name, re.I))
        cast.append({"name": re.sub(r"\s*\(new\)\s*", "", name, flags=re.I).strip(), "look": look.strip(" ·"), "voice": voice.strip(),
                     "new": new})
    if not cast:
        problems.append("no Cast block")
    out_scenes, warnings, nofov = [], [], []
    marks = list(SCENE.finditer(text))
    for i, mk in enumerate(marks):
        end_at = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[mk.end():end_at]
        cut = body.find("🔊")
        body = body[:cut] if cut != -1 else body
        heading = re.match(r"^Scene\s+\d+\s*[-–:]?\s*(.*)$", mk.group(0))
        t = TIME.search(body)
        if not t:
            problems.append(f"scene {mk.group(1)} has no Time line")
        fov = _line(body, "FOV")
        if not re.fullmatch(r"[\d.]+", fov or ""):
            nofov.append(mk.group(1))
        tone = _line(body, "Tone")
        lines = []
        for d in DIALOGUE.finditer(body):
            said = d.group(2).strip()
            if not said or said.lower().startswith("(none"):
                continue
            if not d.group(1):
                problems.append(f"scene {mk.group(1)}: a Dialogue line has no speaker")
            lines.append({"speaker": (d.group(1) or "").strip(), "text": said.strip("“”\" "), "tone": tone})
        camera = _line(body, "Camera")
        if not camera:
            problems.append(f"scene {mk.group(1)} has no Camera line")
        sound = _line(body, "Sound")
        out_scenes.append({
            "n": int(mk.group(1)), "name": (heading.group(1) if heading else "").strip(),
            "t0": float(t.group(1)) if t else None, "t1": float(t.group(2)) if t else None,
            "camera": camera, "fov": float(fov) if re.fullmatch(r"[\d.]+", fov or "") else None,
            "action": _line(body, "Character"), "lines": lines, "sounds": SFX_ID.findall(sound)})
    if not out_scenes:
        problems.append("no scenes")
    if problems:
        raise ValueError(problems)
    title = field(text, "Title") or ""
    if nofov:
        warnings.append(f"no FOV line in scene {', '.join(nofov)} (Studio uses its default)")
    for k in ("Title", "Description", "Setting"):
        if not field(text, k):
            warnings.append(f"no {k} line")
    if not re.search(r"^\s*Loop:\s*(?:yes|no)\b", text, re.M | re.I):
        warnings.append("no Loop: yes/no line")
    if not cues(text):
        warnings.append("no 🔊 Audio track")
    return {"title": title, "description": field(text, "Description") or "", "cast": cast,
            "setting": field(text, "Setting") or "", "scenes": out_scenes, "audio_track": cues(text), "warnings": warnings}


# ================================================================== quality gate
# Every check a script must pass before it is saved. ONE list: the writer pipeline, the scan window, the list badge and
# REPORT.md all read it. To add a check: add a row here and a function in CHECK_FNS (kind "code") or a key in the
# judge's answer (kind "model", see server.JUDGE_PROMPT).
CHECKS = [
    # id, group, name, kind
    ("title", "Format & rules", "Title: “POV:”, one emoji + hashtags, ≤ 100 chars", "code"),
    ("description", "Format & rules", "Description: no “POV:”, ends with a question + one emoji + hashtags", "code"),
    ("length", "Format & rules", "Total length ≤ 22 s (aim 10-18 s)", "code"),
    ("contiguous", "Format & rules", "Scenes back to back (no gaps or overlaps)", "code"),
    ("scene_count", "Format & rules", "4 to 8 scenes", "code"),
    ("hook", "Format & rules", "Scene 1 starts at 0.0 s with dialogue + sound + movement", "code"),
    ("scene_sounds", "Format & rules", "Every scene has a sound, a big one on the punchline (sus: on the reveal or the re-sus)", "code"),
    ("sound_ids", "Format & rules", "Sounds exist in the SFX library and are not flagged", "code"),
    ("audio_track", "Format & rules", "Audio track inside the video and matching the scene sounds", "code"),
    ("cast_size", "Characters & dialogue", "Noncha + 1 to 3 other characters", "code"),
    ("speakers", "Characters & dialogue", "Speakers are in the Cast; cast matches the cast bible", "code"),
    ("dialogue_fit", "Characters & dialogue", "Dialogue fits its scene (~2.5 words/s + pauses)", "code"),
    ("first_line", "Characters & dialogue", "First line ≤ 6 words (sus: ≤ 8) (hook)", "code"),
    ("no_map", "Content", f"Never mentions “{MAP}”", "code"),
    ("safe", "Content", "No real brands or people; advertiser-friendly", "code+model"),
    ("follows_idea", "Content", "Follows the idea: premise and punchline are there", "model"),
    ("beats", "Content", "Structure follows the format's beat outline", "code"),
    ("not_copy", "Content", "Not a structural copy of the last 10 scripts", "code"),
    ("joke", "Content", "Joke check: clear punchline, a 12-year-old gets it", "model"),
    ("loop", "Content", "A “Loop: yes/no” line; with yes, the last shot matches the first shot's framing", "code"),
    ("fov", "Format & rules", "Every scene has an FOV line (Roblox Studio)", "code"),
    ("consistency", "Story", "Reveal details match the setup (counts, names, objects)", "model"),
    ("lines_before", "Story", "At most 5 dialogue lines before the reveal/punchline", "code"),
    ("catchphrase", "Story", "Catchphrase max once, and not when one of the last 2 scripts had one", "code"),
    ("no_explain", "Story", "Nothing after the punchline explains it (max 1 short line)", "model"),
    ("title_spoil", "Story", "Title doesn't give away the mechanic or the reveal", "model"),
    ("early_guess", "Story", "Not guessable early: a critic who sees only the first half can't name the reveal", "model"),
    ("hook_sus", "Sus mode", "Hook: the first line is suspicious out of context", "model"),
    ("sus_dark", "Sus mode", "Sus lines are DARK out of context (not just odd)", "model"),
    ("hard_limits", "Sus mode", "Hard limits: no gore/violence shown, nothing sexual, no self-harm, nothing dangerous to copy", "code+model"),
    ("reaction", "Sus mode", "Reaction shot (Noncha reacts, any framing) within the first 3 s", "code"),
    ("resus", "Sus mode", "Re-sus ending in the last 1-2 s, darker than the hook", "code+model"),
    ("resus_visible", "Sus mode", "Re-sus payoff is visible on screen, not only spoken", "model"),
    ("fits_setting", "Story", "Every character has a reason to be in this setting and keeps their cast-sheet role (family stays family; jobs are a new role)", "code+model"),
    ("variety", "Sus mode", "Variety vs the last scripts: “nobody”, main character, reaction gag + shot, light/bed sound, action, emoji, reveal/re-sus sound, beat structure", "code"),
    ("hindsight", "Sus mode", "Hindsight: every sus line is 100% innocent once you know the truth", "model"),
]
CHECK_IDS = [c[0] for c in CHECKS]
MODEL_CHECKS = [c[0] for c in CHECKS if "model" in c[3]]

BRANDS = ["nike", "adidas", "puma", "gucci", "mcdonald's", "mcdonalds", "burger king", "kfc", "wendy's", "taco bell", "subway",
          "chick-fil-a", "starbucks", "coca-cola", "coca cola", "coke", "pepsi", "sprite", "fanta", "red bull", "monster energy",
          "prime hydration", "doritos", "takis", "oreo", "skittles", "m&m's", "pringles", "cheetos", "lego", "nintendo", "playstation",
          "xbox", "fortnite", "minecraft", "iphone", "ipad", "apple", "samsung", "android", "tiktok", "instagram", "snapchat",
          "discord", "netflix", "disney", "spotify", "amazon", "walmart", "target store", "costco", "ikea", "tesla", "google",
          "stanley cup", "barbie", "pokemon", "pokémon", "mrbeast", "mr beast", "taylor swift", "elon musk"]
UNSAFE = ["sex", "sexy", "nude", "naked", "kiss", "kissing", "drugs", "drug", "weed", "vape", "vaping", "beer", "alcohol",
          "drunk", "cigarette", "smoking", "blood", "bloody", "gore", "kill yourself", "kys", "suicide", "porn"]
GENERIC_SOUNDS = re.compile(r"^(?:sfx_(?:whoosh|swish|pop|tick|bed)_?|meme_(?:whoosh|pop)$)")
GENERIC_SCENES = {"setup", "the setup", "intro", "hook", "the hook", "punchline", "the punchline", "reveal", "the reveal",
                  "ending", "the end", "reaction", "the reaction", "aftermath"}
BIG_TAGS = {"punchline", "shock", "fail", "win", "hit_big", "crash", "thunder"}
BEAT = re.compile(r"^\s*Beat:\s*(.+)$", re.M)


def dialogue_lines(text):
    """[(scene n, speaker, line)] in order, stage directions in brackets removed."""
    out = []
    for s in scenes(text):
        for d in DIALOGUE.finditer(s["body"]):
            line = d.group(2).strip()
            if line and not line.lower().startswith("(none"):
                out.append((s["n"], (d.group(1) or "").strip(), re.sub(r"\([^)]*\)", " ", line).strip()))
    return out


def catchphrase_uses(text, phrases):
    """How often any cast catchphrase is spoken (punctuation and case ignored)."""
    said = " | ".join(norm(l) for _, _, l in dialogue_lines(text))
    return sum(len(re.findall(rf"(?<![a-z0-9]){re.escape(norm(p))}(?![a-z0-9])", said)) for p in phrases if norm(p))


QUOTE = re.compile(r"(?:^|(?<=[\s:(]))['‘“\"](.+?)['’”\"](?=[\s.,!?:;)]|$)")


def quoted(text):
    """The quoted parts of a title: 'he can't know' counts as one quote (apostrophes inside words are fine)."""
    return QUOTE.findall(text or "")


def flagged(s):
    """A library sound marked “check” (a meme sound that is suspiciously short or long). Never offered to the writer."""
    return s.get("category") == "meme" and (s.get("duration", 1) < 0.4 or s.get("duration", 1) > 5)


def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def cast_block(text):
    """[(name, look, voice, new)] from the Cast block."""
    m = re.search(r"^Cast:\s*\n((?:[ \t]+.+\n?)+)", text, re.M)
    out = []
    for line in (m.group(1).splitlines() if m else []):
        name, _, rest = line.strip().partition(":")
        look, _, voice = rest.partition("· voice:")
        out.append((re.sub(r"\s*\(new\)\s*", "", name, flags=re.I).strip(), look.strip(" ·"), voice.strip(),
                    bool(re.search(r"\(new\)", name, re.I))))
    return out


# jobs a recurring cast member does NOT have: when the text gives someone one of these, the Cast needs a "(new)" role for it
ROLE_WORDS = {
    "manager": r"(?:store |shop )?manager", "cashier": r"cashier", "clerk": r"(?:store |shop )?clerk",
    "store worker": r"(?:store|shop) (?:worker|employee|owner)", "teacher": r"teacher|principal|substitute",
    "nurse": r"nurse", "doctor": r"doctor", "coach": r"coach", "waiter": r"waiter|waitress", "chef": r"chef",
    "janitor": r"janitor|caretaker", "librarian": r"librarian", "lunch lady": r"lunch lady", "delivery": r"delivery (?:guy|person|man|driver)|mail ?man|courier",
    "police officer": r"police officer|policeman|sheriff", "lifeguard": r"lifeguard", "bus driver": r"bus driver",
    "dentist": r"dentist", "vet": r"\bvet\b"}
# places that need staff: a family member alone there "after class / at closing time" is playing a job they don't have
STAFF_PLACES = [(r"\b(?:classroom|teacher'?s desk|staff ?room|school office)\b", "teacher", r"teacher|principal"),
                (r"\b(?:behind the (?:counter|register|till)|stock ?room|back office of the (?:store|shop))\b", "store worker",
                 r"manager|cashier|clerk|worker|employee|owner")]
FAMILY = ("mom", "dad", "grandma", "grandpa", "big sister", "little brother")
ADULT_FAMILY = ("mom", "dad", "grandma", "grandpa")  # kids belong in a classroom; adults there need a reason


def role_problems(text, only=None):
    """Code half of "fits_setting": a cast member called by a job the cast sheet doesn't give them (Mom = "the manager"), or a
    family member running a classroom/shop with no "(new)" role for that job. A side character marked "(new)" may have the job."""
    cb = cast_block(text)
    if not cb:
        return []
    names = [n for n, _, _, new in cb if not new]
    # who may have a job: "(new)" side characters, and recurring cast members who are not family (e.g. a recurring Teacher)
    new_roles = " ".join(f"{n} {look}" for n, look, _, new in cb if new or n.lower() not in FAMILY).lower()
    words = only if only is not None else " ".join(filter(None, [field(text, "Title"), field(text, "Description"), field(text, "Setting")]
                                                                 + re.findall(r"^\s*Character:\s*(.*)$", text, re.M)))
    out = []
    for role, rx in ROLE_WORDS.items():
        m = re.search(rf"\b(?:{rx})s?\b(?!['’]s)", words, re.I)  # "the dentist's waiting room" is a place, not a role
        if m and not re.search(rf"\b(?:{rx})", new_roles, re.I):
            who = next((n for n in names if n.lower() in FAMILY), None)
            out.append(f"“{m.group(0)}” is a job nobody in the cast has" + (f" (is it {who}? {who} stays {who})" if who else "")
                       + f": keep the character as they are, or add a new side character marked “(new)” for the {role}")
    if only is not None:  # e.g. one alternative title
        return out
    setting = field(text, "Setting") or ""
    fam = [n for n in names if n.lower() in ADULT_FAMILY]
    for rx, role, ok_rx in STAFF_PLACES:
        if fam and re.search(rx, setting, re.I) and not re.search(ok_rx, new_roles, re.I):
            out.append(f"{fam[0]} in “{re.search(rx, setting, re.I).group(0)}” with no {role}: {fam[0]} is family, not the {role}. "
                       f"Move the story home, give {fam[0]} a family reason to be there, or add a (new) {role}")
    return out


def scene_names(text):
    return [re.sub(r"^Scene\s+\d+\s*[-–:]?\s*", "", m.group(0)).strip() for m in SCENE.finditer(text)]


def first_line_words(sc):
    for s in sc:
        for d in DIALOGUE.finditer(s["body"]):
            line = d.group(2).strip()
            if line and not line.lower().startswith("(none"):
                return re.sub(r"\([^)]*\)", " ", line)
    return None


def _story_text(text):
    """The parts of a script a viewer sees or hears (no sound ids, no audio track)."""
    keep = []
    for line in text.split("🔊")[0].splitlines():
        if re.match(r"\s*(Title|Description|Setting|Character|Dialogue|Scene)\b", line) or re.match(r"^[ \t]+\w[^:]*:.*·\s*voice:", line):
            keep.append(SFX_ID.sub(" ", line))
    return "\n".join(keep)


def _lcs(a, b):
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            dp[i + 1][j + 1] = dp[i][j] + 1 if x == y else max(dp[i][j + 1], dp[i + 1][j])
    return dp[-1][-1]


def sound_sequence(text):
    """Per scene: the non-generic sounds (whoosh/pop/swish/tick/beds are left out), as one token."""
    out = []
    for s in scenes(text):
        key = tuple(sorted(x for x in s["sounds"] if not GENERIC_SOUNDS.match(x)))
        if key:
            out.append(key)
    return out


def structural_match(a, b):
    """(matching scene names, length of the common sound sequence) between two scripts."""
    na = {norm(n) for n in scene_names(a)} - GENERIC_SCENES - {""}
    nb = {norm(n) for n in scene_names(b)} - GENERIC_SCENES - {""}
    return len(na & nb), _lcs(sound_sequence(a), sound_sequence(b))


def _ok(detail=""):
    return ("pass", detail)


def _bad(detail):
    return ("fail", detail)


def _na(detail):
    return ("n/a", detail)


def code_checks(text, ctx):
    """Runs every “code” check. ctx: library (manifest sounds), bible ({lower name: {look, voice}}), fmt (catalog entry or None),
    loop (bool), others ([(id, text)] of the last saved scripts, not this one). Returns {id: (status, detail)}."""
    lib = {s["id"]: s for s in ctx.get("library", [])}
    sc = scenes(text)
    timed = [s for s in sc if s["start"] is not None]
    r = {}
    w, _ = check(text, list(lib))

    def pick(prefixes):
        return [x for x in w if any(x.startswith(p) for p in prefixes)]

    t = pick(("No Title", "Title"))
    tt = field(text, "Title") or ""
    if ctx.get("mode") == "sus" and tt and not any(len(re.findall(r"\w+", x)) >= 2 for x in quoted(tt)):
        t.append("a sus title quotes the sus line in quotes (e.g. POV: Mom says 'he has to go tonight')")
    r["title"] = _bad("; ".join(t)) if t else _ok()
    d = pick(("No Description", "Description"))
    dd = field(text, "Description") or ""
    body = re.sub(r"\s*#roblox #robloxanimation\s*$", "", dd).rstrip().rstrip("\ufe0f\u200d")
    body = body[:-1].rstrip() if body and is_emoji(body[-1]) else body
    if dd and not re.search(r"\?[!?]*$", body):
        d.append("Description must end with a question viewers want to answer, before the emoji (e.g. “who took the 4th bite? 👀”)")
    r["description"] = _bad("; ".join(d)) if d else _ok()
    length = timed[-1]["end"] if timed else None
    if length is None:
        r["length"] = _bad("no scene has a Time line")
    else:
        msg = pick(("Video is", "Video length says"))
        r["length"] = _bad("; ".join(msg)) if msg else _ok(f"{length:g} s")
    gaps = pick(("Gap between", "Scene ", "Scenes without"))
    gaps = [x for x in gaps if re.search(r"overlaps|Gap|no length|without a Time|starts at", x) and "words need" not in x]
    r["contiguous"] = _bad("; ".join(gaps)) if gaps else _ok()
    r["scene_count"] = _ok(f"{len(sc)} scenes") if MIN_SCENES <= len(sc) <= MAX_SCENES else _bad(f"{len(sc)} scenes; it must be {MIN_SCENES} to {MAX_SCENES}")

    # hook: scene 1 at 0.0 with dialogue + sound + movement
    if not sc:
        r["hook"] = _bad("no scenes")
    else:
        s1, miss = sc[0], []
        if s1["start"] is None or abs(s1["start"]) > TOL:
            miss.append(f"starts at {s1['start']}s, not 0.0 s")
        if not s1["dialogue"]:
            miss.append("no dialogue")
        if not s1["sounds"]:
            miss.append("no sound")
        act = (re.search(r"^\s*Character:\s*(.*)$", s1["body"], re.M) or [None, ""])[1]
        cam = (re.search(r"^\s*Camera:\s*(.*)$", s1["body"], re.M) or [None, ""])[1]
        if not act.strip() or (re.search(r"\b(static|still|frozen|motionless)\b", act, re.I) and re.search(r"\bstatic\b", cam, re.I)):
            miss.append("no movement in the first shot")
        cl = cues(text)
        if cl and min(float(c.get("t", 99)) for c in cl) > 0.3:
            miss.append("the first sound cue is not at 0.0 s")
        r["hook"] = _bad("Scene 1: " + ", ".join(miss)) if miss else _ok()

    # every scene has a sound + a big one on the punchline
    silent = [str(s["n"]) for s in sc if not s["sounds"]]
    beats_in = [(s, (BEAT.search(s["body"]) or [None, ""])[1].strip().lower()) for s in sc]
    key = "reveal" if ctx.get("mode") == "sus" else "punchline"
    punch = [s for s, b in beats_in if key in b] or [s for s, b in beats_in if "punchline" in b] or sc[-2:]
    if ctx.get("mode") == "sus":  # the big sound may also wait for the re-sus (a reveal in dead silence)
        punch += [s for s, b in beats_in if re.search(r"\bre-?sus\b", b) and s not in punch]
    big = any(any(lib.get(x, {}).get("category") == "meme" or BIG_TAGS & set(lib.get(x, {}).get("tags", [])) for x in s["sounds"])
              for s in punch)
    probs = ([f"scene {', '.join(silent)} has no sound"] if silent else []) + \
            ([] if big or not sc else [f"the punchline scene ({', '.join(str(s['n']) for s in punch)}) has no big sound (a meme_ sound or a hit/crash)"])
    r["scene_sounds"] = _bad("; ".join(probs)) if probs else _ok()

    used = sorted({x for s in sc for x in s["sounds"]} | {str(c.get("sfx")) for c in cues(text)})
    unknown = [x for x in used if x not in lib]
    flag = [x for x in used if x in lib and flagged(lib[x])]
    probs = ([f"not in the library: {', '.join(unknown)}"] if unknown else []) + ([f"flagged “check”: {', '.join(flag)}"] if flag else [])
    r["sound_ids"] = _bad("; ".join(probs)) if probs else _ok()

    # audio track: inside the video and matching every scene's Sound line
    cl, probs = cues(text), []
    if not cl:
        probs.append("no 🔊 Audio track block")
    if length is not None:
        late = [f"{c.get('sfx')} @ {c.get('t')}s" for c in cl if not (0 <= float(c.get("t", 0)) <= length)]
        if late:
            probs.append(f"cues outside 0-{length:g}s: " + ", ".join(late))
    for s in timed:
        for x in s["sounds"]:
            if not any(c.get("sfx") == x and s["start"] - 0.3 <= float(c.get("t", -9)) <= s["end"] + 0.05 for c in cl):
                probs.append(f"scene {s['n']}: {x} has no cue between {s['start']:g} and {s['end']:g}s")
    for c in cl:
        ct = float(c.get("t", -9))
        near = [s for s in timed if s["start"] - 0.3 <= ct < s["end"] + 0.05]  # a cue may lead its scene by 0.3 s
        home = next((s for s in timed if s["start"] - 0.05 <= ct < s["end"] + 0.05), near[0] if near else None)
        if home and not any(c.get("sfx") in s["sounds"] for s in near) and not str(c.get("sfx", "")).startswith("sfx_bed_"):
            probs.append(f"cue {c.get('sfx')} @ {ct:g}s is not in scene {home['n']}'s Sound line")
    r["audio_track"] = _bad("; ".join(probs[:4]) + (f" (+{len(probs) - 4} more)" if len(probs) > 4 else "")) if probs else _ok()

    # cast
    cb = cast_block(text)
    names = [c[0] for c in cb]
    others = [n for n in names if n.lower() != "noncha"]
    if not cb:
        r["cast_size"] = _bad("no Cast block")
    elif "noncha" not in [n.lower() for n in names]:
        r["cast_size"] = _bad("Noncha is not in the Cast")
    elif not 1 <= len(others) <= 3:
        r["cast_size"] = _bad(f"{len(others)} other characters ({', '.join(others) or 'none'}); it must be 1 to 3")
    else:
        r["cast_size"] = _ok(", ".join(names))
    sp = [x for x in w if "speaker" in x or x.startswith("No Cast")]
    bible = ctx.get("bible") or {}
    for name, look, voice, new in cb:
        b = bible.get(name.lower())
        if b and not new:
            diff = [k for k, v in (("look", look), ("voice", voice)) if b.get(k) and norm(v) != norm(b[k])]
            if diff:
                sp.append(f"{name}: {' and '.join(diff)} differ from the cast bible (“{b.get(diff[0])}”)")
    r["speakers"] = _bad("; ".join(sp)) if sp else _ok()
    fit = [x for x in w if "words need" in x]
    speech = ctx.get("speech")
    if speech is not None:  # measured with the preview voices instead of the 2.5 words/s estimate
        fit = []
        for s in timed:
            if s["n"] in speech:
                need = speech[s["n"]] + pause_seconds(s["body"])
                have = s["end"] - s["start"]
                if need > have + 0.2:
                    fit.append(f"Scene {s['n']}: the lines take {need:.1f}s spoken (measured with the preview voices) but the scene is "
                               f"{have:.1f}s: cut words or make the scene longer")
    def max_words(x):
        m = re.search(r"scene is ([\d.]+)", x)
        return f"{x} (max ~{int(float(m.group(1)) * WORDS_PER_SEC)} words)" if m else x
    r["dialogue_fit"] = _bad("; ".join(max_words(x) for x in fit)) if fit else _ok("measured with the preview voices" if speech is not None else "estimated at 2.5 words/s")
    fl = first_line_words(sc)
    n = len(re.findall(r"[A-Za-z0-9'’]+", fl or ""))
    cap = 8 if ctx.get("mode") == "sus" else 6  # the sus hook may take 8 words
    r["first_line"] = _bad("no dialogue at all") if fl is None else _bad(f"the first line has {n} words (max {cap}): “{fl.strip(' “”')}”") if n > cap else _ok(f"{n} words")

    hits = [m.group(0) for m in re.finditer(rf"[^\n]{{0,25}}\b{MAP}\b[^\n]{{0,25}}", text, re.I)]
    r["no_map"] = _bad(f"“{MAP}” appears {len(hits)}×: “{hits[0].strip()}”") if hits else _ok()

    story = _story_text(text).lower()
    found = sorted({b for b in BRANDS + UNSAFE if re.search(rf"(?<![a-z0-9]){re.escape(b)}(?![a-z0-9])", story)})
    r["safe"] = _bad("contains: " + ", ".join(found)) if found else _ok()

    # beats: every beat of the format's outline, in order, on the scenes' Beat lines
    fmt = ctx.get("fmt")
    if not fmt or not fmt.get("beats"):
        r["beats"] = _na("no format chosen (free idea)")
    else:
        want = [b["id"] for b in fmt["beats"]]
        optional = {b["id"] for b in fmt["beats"] if b.get("optional")}
        got = [norm(b) for _, b in beats_in]
        missing = [f"scene {s['n']}" for s, b in beats_in if not b]
        pos, order_ok, absent = -1, True, []
        for b in want:
            idx = [i for i, g in enumerate(got) if norm(b) == g or norm(b) in g]
            if not idx:
                if b not in optional:
                    absent.append(b)
            elif max(idx) < pos:
                order_ok = False
            else:
                pos = min(i for i in idx if i >= pos) if any(i >= pos for i in idx) else pos
        probs = ([f"no Beat line in {', '.join(missing)}"] if missing else []) + \
                ([f"missing beats: {', '.join(absent)}"] if absent else []) + ([] if order_ok else ["beats are out of order"])
        r["beats"] = _bad(f"{fmt['name']}: " + "; ".join(probs)) if probs else _ok(fmt["name"] + ": " + " → ".join(want))

    rp = role_problems(text)
    r["fits_setting"] = _bad("; ".join(rp)) if rp else _ok()

    nofov = [str(s["n"]) for s in sc if not re.search(r"^\s*FOV:\s*\d", s["body"], re.M)]
    r["fov"] = _bad(f"no FOV line in scene {', '.join(nofov)}") if nofov else _ok()
    r["consistency"] = ("pending", "")
    # story rules (every mode)
    ri = reveal_index(sc)
    dl = dialogue_lines(text)
    before = [l for l in dl if sc and l[0] < sc[ri]["n"]]
    r["lines_before"] = _bad(f"{len(before)} dialogue lines before the reveal (scene {sc[ri]['n']}); max 5: cut the weakest") \
        if len(before) > 5 else _ok(f"{len(before)} lines before scene {sc[ri]['n'] if sc else '?'}")
    phrases = ctx.get("catchphrases") or []
    n_cp = catchphrase_uses(text, phrases)
    before_this = [(oid, other) for oid, other in (ctx.get("others") or []) if not ctx.get("sid") or oid < ctx["sid"]][:2]
    recent = [oid for oid, other in before_this if catchphrase_uses(other, phrases)]
    if n_cp > 1:
        r["catchphrase"] = _bad(f"a catchphrase is said {n_cp}× (max once; most scripts have none)")
    elif n_cp and recent:
        r["catchphrase"] = _bad(f"uses a catchphrase, but script {recent[0]} (one of the last 2) already did: cut it")
    else:
        r["catchphrase"] = _ok(f"{n_cp}× in this script" + (f"; last 2 scripts: {len(recent)} with one" if phrases else ""))
    for k in ("no_explain", "title_spoil", "early_guess"):
        r[k] = ("pending", "")
    # sus mode
    if ctx.get("mode") != "sus":
        for k in SUS_ONLY:
            r[k] = _na("sus mode only")
    else:
        r["hook_sus"] = ("pending", "")
        r["sus_dark"] = ("pending", "")
        r["resus_visible"] = ("pending", "")
        st = _story_text(text)
        hits = sorted({m.group(0).lower() for m in DANGER.finditer(st)})
        pain = sorted({m.group(0).lower() for m in PAIN.finditer(st)})
        r["hard_limits"] = (_bad("check this (hard limits): " + ", ".join(hits)) if hits else
                            _bad("pain/abuse wording, not the right kind of dark (use gone, buried, deleted, won't wake up): "
                                 + ", ".join(pain)) if pain else _ok())
        r["hindsight"] = ("pending", "")
        vp = variety_problems(variety_features(text), ctx.get("variety_recent") or [])
        r["variety"] = _bad("; ".join(vp)) if vp else _ok()
        beats_l = [(s, (BEAT.search(s["body"]) or [None, ""])[1].lower()) for s in timed]
        rx = [s for s, b in beats_l if "reaction" in b]
        if not rx:
            r["reaction"] = _bad("no scene with Beat: reaction (Noncha freezes, close-up, snap zoom, sting)")
        elif rx[0]["start"] > 3 + TOL:
            r["reaction"] = _bad(f"the reaction shot starts at {rx[0]['start']:g}s; it must start within the first 3 s")
        elif not (re.search(r"^\s*Camera:\s*(.*)$", rx[0]["body"], re.M) or [None, ""])[1].strip():
            r["reaction"] = _bad(f"scene {rx[0]['n']} (reaction): no Camera line (how do we see him react?)")
        else:
            r["reaction"] = _ok(f"scene {rx[0]['n']} at {rx[0]['start']:g}s")
        rs = [s for s, b in beats_l if re.search(r"\bre-?sus\b", b)]
        if not rs or rs[-1] is not (timed[-1] if timed else None):
            r["resus"] = _bad("the last scene needs Beat: resus (one line or image that makes it suspicious again)")
        elif sum(s["end"] - s["start"] for s in rs) > 2.5 + TOL:
            r["resus"] = _bad(f"the re-sus ending takes {sum(s['end'] - s['start'] for s in rs):g}s; keep it to the last 1-2 s")
        elif not any(s["start"] > sc[ri]["start"] for s in rs):
            r["resus"] = _bad("the re-sus ending must come after the reveal")
        else:
            r["resus"] = _ok(f"scene {rs[-1]['n']}")

    worst = None
    for oid, other in ctx.get("others", []):
        nm, snd = structural_match(text, other)
        score = max(nm, snd)
        if worst is None or score > worst[0]:
            worst = (score, oid, nm, snd)
    if worst and worst[0] >= 3:
        r["not_copy"] = _bad(f"{worst[2]} scene names and {worst[3]} scene sounds in the same order as script {worst[1]} (max 2)")
    else:
        r["not_copy"] = _ok(f"compared with {len(ctx.get('others', []))} scripts" + (f", closest {worst[0]} matching scenes ({worst[1]})" if worst else ""))

    declared = re.search(r"^\s*Loop:\s*yes\b", text, re.M | re.I)
    if not re.search(r"^\s*Loop:\s*(?:yes|no)\b", text, re.M | re.I):
        r["loop"] = _bad("no “ Loop: yes” or “ Loop: no” line in the Short Overview (right under “ Video length:”)")
    elif not (ctx.get("loop") or declared):
        r["loop"] = _na("the script says Loop: no")
    elif len(sc) < 2:
        r["loop"] = _bad("not enough scenes")
    else:
        def frame(s):
            cam = (re.search(r"^\s*Camera:\s*(.*)$", s["body"], re.M) or [None, ""])[1].lower()
            fov = (re.search(r"^\s*FOV:\s*([\d.]+)", s["body"], re.M) or [None, ""])[1]
            shot = re.findall(r"extreme close-up|close-up|medium|wide|top-down|over-the-shoulder|low angle|high angle|first-person|eye level", cam)
            return cam, fov, set(shot)
        c1, f1, s1 = frame(sc[0])
        cl_, fl_, sl = frame(sc[-1])
        said = re.search(r"(same|match\w*|exactly)[^.]{0,40}(scene 1|first shot|opening)", cl_)
        if said or (f1 and f1 == fl_ and s1 & sl):
            r["loop"] = _ok()
        else:
            r["loop"] = _bad(f"last shot (FOV {fl_ or '?'}, {', '.join(sl) or 'no framing'}) does not match Scene 1 (FOV {f1 or '?'}, {', '.join(s1) or 'no framing'})")
    return r


SUS_ONLY = ("variety", "hook_sus", "sus_dark", "hard_limits", "reaction", "resus", "resus_visible", "hindsight")
# things a kid could copy, or harm shown: checked in the story text of sus scripts (the model check covers the rest)
DANGER = re.compile(r"\b(?:(?:in|into|inside)\s+(?:the\s+|a\s+)?(?:car\s+)?(?:trunk|fridge|freezer|dryer|washing machine|oven)|"
                    r"on\s+the\s+roof|lighter|matches|set\s+(?:it\s+)?on\s+fire|knife|knives|gun|stab\w*|suicid\w*|"
                    r"hang(?:s|ed|ing)?\s+(?:him|her|them)self)\b", re.I)
# dark is fine (gone, buried, deleted, "won't wake up"); pain, torture and abuse are not
PAIN = re.compile(r"\b(?:scream\w*|cry(?:ing)?|cries|sob\w*|beg(?:s|ged|ging)?|whimper\w*|torture\w*|tortur\w*|"
                  r"hurt(?:s|ing)?|pain(?:ful)?|suffer\w*|bleed\w*|blood\w*|gore|"
                  r"tie (?:him|her|them) (?:up|down)|tied (?:up|down)|chain(?:ed)? (?:him|her|them)|restrain\w*|gag(?:ged)? (?:him|her)|"
                  r"stop(?:s|ped)? (?:fighting|struggling|wiggling|kicking|breathing)|hit (?:him|her|them)|beat (?:him|her|them)|"
                  r"punch\w* (?:him|her|them)|choke\w*|strangl\w*|when i touch (?:him|her))\b", re.I)


def banned_words(text):
    """Hard-limit and pain/abuse keywords: a reason string, else None (used by the brainstorm filter and the title check)."""
    hits = sorted({m.group(0).lower() for m in DANGER.finditer(text)} | {m.group(0).lower() for m in PAIN.finditer(text)})
    return ("hard limit / pain words: " + ", ".join(hits)) if hits else None


# Titles that may get limited ads on YouTube. NOT a block: the scripts stay as dark as they are; the page shows a small warning
# chip with the reason, so a title can be toned down before upload. (banned_words() is the hard block, this is only a flag.)
# a person a dark verb can land on: him, your little brother, the twins, Noncha
_PERSON = (r"(?:him|her|them|you|noncha|(?:(?:your|my|his|her|our|the|little|baby|big|baby's)\s+)*"
           r"(?:brother|sister|son|daughter|kid|kids|child|baby|twins|grandpa|grandma|cousin|friend|neighbou?r))")
AD_RISK = [
    (r"\bdrown\w*|\b(?:keep|hold|push)\w* (?:him|her|them|it) under\b|\bunder ?water (?:till|until)\b|\bstop\w* breathing\b|"
     r"can'?t breathe", "drowning / not breathing"),
    (r"\bsever\w*|\bdecapitat\w*|\bdismember\w*|\b(?:chop|cut|saw|rip)\w* (?:off )?(?:his |her |the )?(?:head|hand|arm|leg|finger|foot|ear)s?\b|"
     r"\b(?:head|hand|arm|leg|finger|foot|ear)s? (?:off|in (?:a|the) (?:box|bag|freezer|jar))\b|\bfor the (?:head|hand|arm|leg|finger)s?\b",
     "a body part cut off or handled as an object"),
    (r"\b(?:kill\w*|murder\w*|dead|die[sd]?|dying|bur(?:y|ied|ying)|strangl\w*|get(?:ting)? rid of)\b[^.!?]{0,30}\b(?:little |baby )?"
     r"(?:brother|sister|son|daughter|kid|child|children|baby|toddler)\b|\b(?:brother|sister|son|daughter|kid|child|baby|toddler)s?\b"
     r"[^.!?]{0,25}\b(?:kill\w*|murder\w*|is dead|won'?t wake|stopped breathing)\b", "killing / a dead child"),
    (r"\b(?:kill\w*|murder\w*|slaughter\w*|corpse|dead body|body bag)\b", "an explicit killing word"),
    (r"\bstop\w* moving\b|\bwon'?t (?:ever )?wake(?: up)?\b|\bnot (?:moving|waking up)\b|\blifeless\b|\b(?:the|a|his|her) body\b|"
     r"\bcover (?:him|her|them|it) up\b|\bcold (?:and still|now)\b|\bgone for good\b|\bdead\b", "implied death / a body that doesn't move"),
    (r"\bbur(?:y|ied|ies|ying|ial)\b|\bgraves?\b|\bdig (?:a |the |his |her )?(?:hole|grave)\b|\bin the ground\b|\bsix feet\b", "burial"),
    (rf"\b{_PERSON}\b[^.!?']{{0,25}}\b(?:silent|silenced|quiet for good|quiet forever)\b|\b(?:silenc|shut|hush)\w* {_PERSON}\b|"
     rf"\bkeep {_PERSON} quiet\b|\bmake {_PERSON} (?:stop talking|go quiet)\b", "silencing someone"),
    (rf"\b(?:get(?:ting)? rid of|delet\w*|eras\w*|dispos\w* of|vanish\w*) {_PERSON}\b|\b(?:{_PERSON}|he|she|they|he's|she's) (?:has|have|needs?|got) to (?:go|disappear)\b(?! to\b| home\b| back\b| out\b)|"
     rf"\bmake {_PERSON} disappear\b|\bnobody (?:will )?(?:ever )?finds? (?:him|her|them|the body)\b", "getting rid of / deleting a person"),
    (rf"\b(?:tie|tied|tying|chain\w*|lock\w*|hold|held|holding|pin|pinn\w*) {_PERSON} (?:down|in)\b|\b(?:tie|tied|tying|chain\w*) {_PERSON} up\b", "restraining someone"),
    (rf"\b(?:cook|roast|bak|fry|fries|fried|boil|chop|eat|serv)\w* {_PERSON}\b|\b{_PERSON} (?:goes |go )?(?:in|into) the (?:oven|pot|freezer|grinder)\b",
     "cooking or eating a person"),
]


def ad_risk(title):
    """Reasons a title could get limited ads (empty list = fine). Non-blocking."""
    t = re.sub(r"#\S+", "", title or "")
    out = []
    for rx, why in AD_RISK:
        m = re.search(rx, t, re.I)
        if m and why not in out:
            out.append(f"{why} (“{m.group(0).strip()}”)")
    return out


def reveal_index(sc):
    """Index of the first reveal/punchline scene (by its Beat line), else the second-to-last scene."""
    for i, s in enumerate(sc):
        b = (BEAT.search(s["body"]) or [None, ""])[1].lower()
        if "reveal" in b or "punchline" in b:
            return i
    return max(0, len(sc) - 2)


def first_half(text):
    """What a viewer sees and hears in the first half: only Camera / Character / Dialogue lines of the scenes that start
    before half the length. No title, overview, scene names, beats, sounds or tone (they name the reveal)."""
    sc = [s for s in scenes(text) if s["start"] is not None]
    if not sc:
        return ""
    half = sc[-1]["end"] / 2
    out = []
    for s in sc:
        if s["start"] >= half - TOL:
            break
        keep = [l.strip() for l in s["body"].splitlines() if re.match(r"\s*(Camera|Character|Dialogue)\b", l)]
        out.append(f"[{s['start']:g}-{s['end']:g}s]\n" + "\n".join(keep))
    return "\n".join(out)


def scan(text, ctx, judge=None):
    """All rows in CHECKS order: [{id, group, name, kind, status (pass|fail|n/a|pending), detail}].
    judge: the model's answer {id: (status, detail)} or None (model rows are then 'pending')."""
    code = code_checks(text, ctx)
    rows = []
    for cid, group, name, kind in CHECKS:
        st, det = code.get(cid, ("pending", ""))
        if "model" in kind:
            j = (judge or {}).get(cid)
            if kind == "model":
                st, det = j if j else ("n/a", "no idea chosen") if cid == "follows_idea" and not ctx.get("idea") else \
                    code[cid] if code.get(cid, ("",))[0] == "n/a" else ("pending", "")
            elif st == "n/a":
                pass
            elif j and j[0] == "fail" and st == "pass":  # code+model: either one can fail it
                st, det = j
            elif not j and st == "pass":
                st = "pending"
        rows.append({"id": cid, "group": group, "name": name, "kind": kind, "status": st, "detail": det})
    return rows


def summary(rows):
    applicable = [r for r in rows if r["status"] != "n/a"]
    return {"passed": sum(r["status"] == "pass" for r in applicable), "total": len(applicable),
            "failed": sum(r["status"] == "fail" for r in applicable), "pending": sum(r["status"] == "pending" for r in applicable)}


TIME_LINE = re.compile(r"^(\s*Time:\s*)([\d.]+)\s*[-–]\s*([\d.]+)\s*s", re.I)
SCENE_HEAD = re.compile(r"^\s*Scene\s+(\d+)\b", re.I)


def fit_timing(text, speech, max_len=22.0):
    """In code, no model: every scene whose spoken lines (measured, {scene n: s}) don't fit gets longer, and the later scenes and
    audio cues shift. Returns the new text, or None when nothing needs to change or the video would get longer than max_len."""
    if not speech:
        return None
    sc = [s for s in scenes(text) if s.get("end") is not None]
    grow, shift_at = {}, []
    shift = 0.0
    for s in sc:
        need = speech.get(s["n"], 0) + pause_seconds(s["body"])
        have = s["end"] - s["start"]
        d = round(need - have + 0.15, 1) if need > have + 0.2 else 0.0
        shift_at.append((s["start"], s["end"], shift, d))
        grow[s["n"]] = (round(s["start"] + shift, 1), round(s["end"] + shift + d, 1))
        shift += d
    if shift == 0 or sc[-1]["end"] + shift > max_len:
        return None

    def moved(t):
        for a, b, sh, d in shift_at:
            if a - 1e-6 <= t < b - 1e-6:
                return round(t + sh, 1)
        return round(t + shift, 1)
    out, cur = [], None
    for line in text.split("\n"):
        m = SCENE_HEAD.match(line)
        if m:
            cur = int(m.group(1))
        m = TIME_LINE.match(line)
        if m and cur in grow:
            a, b = grow[cur]
            line = f"{m.group(1)}{a:.1f}-{b:.1f}s" + line[m.end():]
            cur = None  # only the first Time line of a scene
        elif CUE.match(line):
            try:
                cue = json.loads(line)
                cue["t"] = moved(float(cue.get("t", 0)))
                line = json.dumps(cue, ensure_ascii=False)
            except (ValueError, TypeError):
                pass
        elif re.match(r"^\s*Video length:\s*[\d.]+", line):
            line = re.sub(r"[\d.]+", f"{round(sc[-1]['end'] + shift, 1):g}", line, count=1)
        out.append(line)
    return "\n".join(out)


# ------------------------------------------------------------------ variety between scripts (code only)
NOBODY = re.compile(r"\bnobody\b|\bno one\b|\bno-one\b", re.I)
REACTION_GAGS = [("sunglasses slip", r"sunglass\w*[^.]{0,40}\b(?:slip|slide|drop|fall)\w*|(?:slip|slide|drop|fall)\w*[^.]{0,30}sunglass"),
                 ("drink spills", r"\b(?:drink|juice|soda|milk|cup|mug|cocoa)\b[^.]{0,40}\b(?:spill|splash|spray)\w*|\bspit[- ]take\b"),
                 ("snack drops", r"\b(?:snack|chips|cookie|cereal|sandwich|popcorn|candy|apple|toast|box)\b[^.]{0,30}\b(?:drop|fall|tumbl)\w*"),
                 ("phone falls", r"\bphone\b[^.]{0,30}\b(?:drop|fall|slip|clatter)\w*"),
                 ("hides", r"\b(?:hides?|ducks?|dives?)\b[^.]{0,20}\b(?:behind|under|into)\b"),
                 ("backs away", r"\b(?:backs?|backing|steps?|stepping|creeps?)\s+(?:slowly\s+)?(?:away|back)\b"),
                 ("freezes mid-bite", r"\bmid[- ](?:bite|chew|sip)\b")]
ACTS_BEATS = [("police call", r"\b(?:police|911|cops?|detective)\b"),
              ("sets a trap", r"\btrap\b"),
              ("runs away", r"\b(?:runs?|running|sprints?|flees?|bolts?)\s+(?:away|off|out)\b"),
              ("hides", r"\b(?:hides?|hiding)\b"),
              ("joins in", r"\b(?:joins?|helps?|grabs? a shovel|plays? along)\b"),
              ("hero rescue", r"\b(?:rescue|save|saves|hero|bursts? in|charges?|crawls? (?:in|under)|i'm coming|hold on)\b")]
MOODS = [("red flicker", r"\bred\b[^.]{0,30}\b(?:flicker|light|glow|tint)\w*|\bflicker\w*[^.]{0,30}\bred\b"),
         ("dark + flashlight", r"\bflashlight|\btorch\b|\bpitch[- ]dark\b|\btotal(?:ly)? dark\b"),
         ("cold blue", r"\b(?:cold|icy|pale)?\s*blue\s+(?:light|glow|tint|moonlight)|\bmoonlight\b"),
         ("TV glow", r"\b(?:tv|television|screen)\s+glow"),
         ("daylight deadpan", r"\b(?:daylight|sunny|bright morning|afternoon sun|normal lighting)\b")]
REACTION_SHOTS = [("snap zoom", r"snap[- ]?zoom|crash[- ]?zoom"), ("whip pan", r"whip[- ]?pan"),
                  ("his POV", r"\bpov\b|first[- ]person|through (?:his|noncha'?s) eyes"), ("dutch angle", r"\bdutch\b|tilted (?:frame|camera|angle)"),
                  ("slow push-in", r"push[- ]?in|creeps? in|dolly in"), ("wide hold", r"\bwide\b"),
                  ("over the shoulder", r"over[- ]the[- ]shoulder"), ("close-up", r"close[- ]?up")]
CAST_NAMES = ["Mom", "Dad", "Big Sister", "Little Brother", "Best Friend", "Grandma", "Grandpa", "Teacher"]


def _first(rules, text):
    for name, rx in rules:
        if re.search(rx, text, re.I):
            return name
    return ""


def variety_features(text):
    """What a script uses, for the rotation: nobody count, hook, main other character, reaction gag, light mood, bed drone,
    acts beat, title emoji. Unknown = "" (never counts as a repeat)."""
    sc = scenes(text)
    beat = lambda s: (BEAT.search(s["body"]) or [None, ""])[1].lower()
    lines = [m.group(2) or "" for s in sc for m in DIALOGUE.finditer(s["body"]) if not (m.group(2) or "").strip().lower().startswith("(none")]
    speakers = [(m.group(1) or "").strip() for s in sc for m in DIALOGUE.finditer(s["body"])]
    others = [sp for sp in speakers if sp and sp.lower() != "noncha"]
    other = max(set(others), key=others.count) if others else ""
    if not other:
        cast = re.search(r"^Cast:\s*\n((?:\s+.*\n)+)", text, re.M)
        names = [l.split(":")[0].strip() for l in (cast.group(1).splitlines() if cast else []) if ":" in l]
        other = next((n for n in names if n.lower() != "noncha"), "")
    rx = next((s["body"] for s in sc if "reaction" in beat(s)), "")
    meme = lambda key: next((x for s in sc if re.search(key, beat(s)) for x in s["sounds"] if x.startswith("meme_")), "")
    beats = [re.sub(r"[^a-z-]+", "", beat(s).split()[0]) if beat(s).split() else "?" for s in sc]
    big_on = next((b for b in ("reveal", "resus") if meme(r"\breveal\b" if b == "reveal" else r"\bre-?sus\b")), "none")
    shape = "-".join(dict.fromkeys(b.replace("re-sus", "resus") for b in beats)) + f" | big sound on {big_on}" if beats else ""
    acts = next((s["body"] for s in sc if "acts" in beat(s) or "act" == beat(s).strip()), "")
    head = text.split("🎥")[0]
    cam = " ".join(re.findall(r"^\s*(?:Camera|Setting|Character):\s*(.*)$", text, re.M))
    title = field(text, "Title") or ""
    emo = [ch for ch in title.split("#")[0] if unicodedata.category(ch) == "So"]
    return {"nobody": sum(len(NOBODY.findall(l)) for l in lines), "hook_nobody": bool(lines and NOBODY.search(lines[0])),
            "other": other, "reaction": _first(REACTION_GAGS, re.sub(r"^\s*(?:Dialogue|Sound|Tone).*$", "", rx, flags=re.M)),
            "mood": _first(MOODS, head + " " + cam), "drone": "sfx_bed_drone" in text,
            "acts": _first(ACTS_BEATS, re.sub(r"^\s*(?:Sound|Tone).*$", "", acts, flags=re.M)), "emoji": emo[-1] if emo else "",
            "reaction_shot": _first(REACTION_SHOTS, (re.search(r"^\s*Camera:\s*(.*)$", rx, re.M) or [None, ""])[1]),
            "reveal_sfx": meme(r"\breveal\b"), "resus_sfx": meme(r"\bre-?sus\b"), "shape": shape}


def variety_problems(f, recent):
    """recent: features of the last saved scripts, newest first. Returns a list of problems (empty = varied enough)."""
    p = []
    if f["nobody"] > 1:
        p.append(f"“nobody/no one” is used {f['nobody']}× (max once per script)")
    if f["hook_nobody"] and any(r["hook_nobody"] for r in recent[:3]):
        p.append("the hook uses “nobody” and one of the last 3 hooks did too")
    if f["other"] and any(r["other"].lower() == f["other"].lower() for r in recent[:2]):
        p.append(f"main other character {f['other']} was also in one of the last 2 scripts: pick someone else from the cast or a new role")
    if f["reaction"] and any(r["reaction"] == f["reaction"] for r in recent[:3]):
        p.append(f"reaction gag “{f['reaction']}” was used in the last 3 scripts")
    if f["mood"] and any(r["mood"] == f["mood"] for r in recent[:2]):
        p.append(f"light mood “{f['mood']}” was used in the last 2 scripts")
    if f["drone"] and len(recent) >= 2 and all(r["drone"] for r in recent[:2]):
        p.append("sfx_bed_drone was the bed sound of the last 2 scripts: use another bed or silence")
    if f["acts"] and any(r["acts"] == f["acts"] for r in recent[:2]):
        p.append(f"Noncha's action “{f['acts']}” was used in the last 2 scripts")
    if f["emoji"] and any(r["emoji"] == f["emoji"] for r in recent[:2]):
        p.append(f"title emoji {f['emoji']} was used in the last 2 scripts")
    g = lambda r, k: r.get(k, "")  # features of scripts read before these keys existed count as unknown
    if f.get("reaction_shot") and any(g(r, "reaction_shot") == f["reaction_shot"] for r in recent[:2]):
        p.append(f"reaction shot “{f['reaction_shot']}” was used in the last 2 scripts (try a slow push-in, a whip pan, his POV, "
                 "a wide hold where only he stops, a dutch angle…)")
    if f.get("reveal_sfx") and any(g(r, "reveal_sfx") == f["reveal_sfx"] for r in recent[:3]):
        p.append(f"reveal sound {f['reveal_sfx']} was used in the last 3 scripts: pick another meme_ sound, or play the reveal in "
                 "silence and save the big sound for the re-sus")
    if f.get("resus_sfx") and any(g(r, "resus_sfx") == f["resus_sfx"] for r in recent[:2]):
        p.append(f"re-sus sound {f['resus_sfx']} was used in the last 2 scripts: pick another one")
    if f.get("shape") and len(recent) >= 3 and all(g(r, "shape") == f["shape"] for r in recent[:3]):
        p.append(f"same structure as the last 3 scripts ({f['shape']}): leave out Noncha's action beat, use two escalations, "
                 "or put the big sound on the re-sus instead of the reveal")
    return p
