"""Checks a script in the house format and returns human-readable warnings.

Used by server.py after every generate/change. No model calls here: only the text and the SFX library.
"""
import json
import re
import unicodedata

WORDS_PER_SEC = 2.5
MAX_SECONDS = 30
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
PAUSE = re.compile(r"(?:(\d+(?:\.\d+)?)|(half a|one|two|three|a))\s*(?:-\s*)?(?:s|sec|secs|second|seconds)\b\s*(?:of\s+)?(?:pause|silence|beat)"
                   r"|(?:pause|silence)\D{0,12}?(\d+(?:\.\d+)?)\s*(?:s|sec|second)", re.I)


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
    out_scenes = []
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
    return {"title": title, "description": field(text, "Description") or "", "cast": cast,
            "setting": field(text, "Setting") or "", "scenes": out_scenes, "audio_track": cues(text)}
