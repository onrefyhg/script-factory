"""Noncha POV Script Factory: trends of this week, idea brainstorm, and POV scripts in the house format.

Run: python3 server.py  (opens http://127.0.0.1:7790). Everything runs through the local `claude` CLI (no API costs).
"""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import brainstorm
import script_check
import sfx_import

APP = Path(__file__).resolve().parent
DATA = APP / "data"
SCRIPTS = DATA / "scripts"
TRENDS = DATA / "trends.json"
IDEAS = DATA / "ideas.json"
HIDDEN_TRENDS = DATA / "hidden_trends.json"
META = DATA / "script_meta.json"  # per script: which brainstorm idea it came from
STATUS = DATA / "status.json"
CALENDAR = DATA / "calendar.json"  # per script: {"posted": "YYYY-MM-DD", "link": youtube url}
STATUSES = ("written", "rendered", "animated", "posted")  # per script: "written" (default) or "rendered"
# terms that are not advertiser-friendly for a kids/teen channel (insults, slurs, sexual, drugs); checked as whole words
BLOCKED_TREND_WORDS = ["chud", "gyatt", "rizzler sex", "sigma male grindset", "goon", "gooning", "edging", "fanum tax sex",
                       "retard", "retarded", "simp", "incel", "porn", "nsfw", "sex", "sexy", "nude", "drug", "drugs", "weed",
                       "vape", "vaping", "bop", "bops", "cocaine", "kys", "suicide", "skibidi toilet rizz sex"]
RULES = DATA / "rules.md"
CAST = DATA / "cast.md"  # the recurring cast ("character bible"); empty = cast.default.md
CLAUDE = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
PORT = 7790
TRENDS_MAX_AGE = 3 * 86400  # refresh automatically when older than 3 days

SCRIPT_PROMPT = """You write scripts for "Noncha", a YouTube Shorts channel with Roblox-style 3D animation (built in Roblox Studio).
Format: a POV comedy sketch about a relatable situation or a current trend. Short, punchy, a bit dumb, ends on one punchline.
Noncha is a boy (he/him).

The rules every video must follow:
{rules}
{map_rule}
{format_rules}
{layout}

{cast}

{sound}

Example of the layout and the humour (do not copy the story):
---
{example}
---

{trend}The idea:
{idea}
{loop}
{extras}"""

EXTRAS_RULES = """AFTER the script, write one line with exactly ===EXTRAS=== and then ONE JSON object (no other text after it):
{"hooks": [3 alternative openings, each different from your Scene 1: {"speaker": cast name, "line": "max 6 words", "shot": "camera + action of the first shot"}],
 "titles": [3 title options in different styles (a question, a bold claim, a situation): {"style": "...", "title": "POV: ... <one emoji> #roblox #robloxanimation"}]}"""

LOOP_RULE = """LOOP ENDING: the last shot must cut seamlessly back into the first shot: end on the same framing, position, lighting and sound
that Scene 1 starts with, so the video loops without a visible cut. Describe that match in the last scene's Camera line."""

SOUND_RULES = """SOUND: sound effects make these videos fun for kids. You may ONLY use these sound ids (id [tags] length):
{library}
Guideline: a 30-second short gets 6-12 sound cues; shorter videos proportionally fewer. Use at most 2-3 "meme_" sounds and save them
for punchlines and big reactions. Use whoosh/pop/swish/ui sounds ("sfx_" ids) for transitions, camera moves and text.
End the script with this block, one cue per line, t = seconds from the start of the video, vol 0.0-1.0:
🔊 Audio track
{{"t": 0.0, "sfx": "sfx_whoosh_1", "vol": 0.8, "note": "camera bump"}}
{{"t": 1.2, "sfx": "meme_vine_boom", "vol": 1.0, "note": "punchline"}}"""

LAYOUT = """Use EXACTLY the layout of the example (same headings, same order):
- Short Overview has a "Cast:" block: one indented line per character, "Name: one-line look · voice: voice description".
  Noncha is always in it. Every character who speaks must be in the Cast.
- The overview line " Video length: <n> seconds" is the ACTUAL length: exactly the end time of the last scene.
- Every scene has " Time: <start>-<end>s" right under the heading. Scenes are back to back from 0.0s with no gaps or overlaps.
- Every dialogue line names the speaker: " Dialogue (Noncha): “...”" or " Dialogue (Dad): “...”". A silent scene: " Dialogue: (none)".
  If two characters talk in one scene, write two Dialogue lines.
- Timing: people speak about 2.5 words per second. Give every scene enough time for its words (plus any pause it describes).
- " Sound: <sound ids>" after Tone in every scene, and the audio track block at the very end (see SOUND below).
Output only the script, nothing before or after it."""

REPAIR_PROMPT = """Here is a script for the Noncha channel:
---
{script}
---
A checker found these problems:
{warnings}

Fix them. If dialogue does not fit, either give the scene more time (shift the next scenes and the audio track cues)
or cut words, but stay within the length rules. Keep the exact same layout and everything else.
Output only the full fixed script, nothing before or after it."""

CHANGE_PROMPT = """Here is a script for the Noncha channel:
---
{script}
---
The rules every video must follow:
{rules}
{map_rule}

{sound}

Change it like this: {change}
Keep everything that already works.
{layout}"""

TRENDS_PROMPT = """Today is {today}. Use web search to find what is trending THIS WEEK with kids and teens:
Roblox games, memes, slang, viral moments, and holidays or events coming up.
Only keep terms that are advertiser-friendly for a channel watched by kids and teens: leave out slurs and insults
(for example "chud"), anything sexual or suggestive, drugs, vaping, self-harm, violence and real-person drama.
Return ONLY a JSON array of max 15 objects {{"name": short name, "type": "game|meme|slang|event|moment"}}. No other text."""

SUS_RULES = """FORMAT: SUS REVEAL (this overrides the length and scene count above).
An innocent, relatable situation turns a little weird. The other character gives an innocent explanation that does not quite add up,
and the last shot PROVES it does not add up. The joke is never said out loud: the viewer fills it in, rewatches and comments.
Structure, 10-15 seconds, 6-7 scenes:
1. Setup (0-2 s): something everyday and innocent (sleepover, gaming, couch, class, car ride...).
2. Something is off (2-4 s): Noncha feels, hears or sees something strange. "Wait... what is that?"
3. Innocent explanation (4-5 s): the other character, smile way too wide: "It's just the remote."
4. Escalation (5-7 s): "Don't worry about it." Extreme close-up, lighting snaps to red, creepy pause.
5. Doubt (7-8 s): Noncha half believes it: "The remote? ...okay."
6. Visual reveal (8-10 s): a wide shot shows the explanation cannot be true (the remote is on the nightstand). Nobody explains it.
7. Hard cut on Noncha's reaction, no answer, so the video loops back to the start.
Copy the STRUCTURE, not the lines: write fresh dialogue for each new situation (not "Don't worry about it" every time).
Style: close-ups with big expressions, a colour shift to red on the turning point, a silence before the reveal, the answer only in the picture.
Keep it ambiguous: "sus" only by implication. Never say or show anything sexual; it must stay fine for kids and advertisers.
The strangeness can also be spooky or gross instead: a sound under the blanket, "don't open that drawer", a smell that is "just the dog" with no dog."""

FORMATS = {
    "pov": {"example": "example.md", "rules": ""},
    "sus": {"example": "example_sus.md", "rules": SUS_RULES},
}


def fmt(name):
    return FORMATS.get(name) or FORMATS["pov"]


JOBS = {}


def read_json(p, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def rules():
    return RULES.read_text() if RULES.exists() else (APP / "rules.default.md").read_text()


def claude(prompt, web=False):
    cmd = [CLAUDE, "-p", prompt, "--output-format", "text"] + (["--allowedTools", "WebSearch"] if web else [])
    p = subprocess.run(cmd, cwd=str(DATA), capture_output=True, text=True, timeout=900)
    if p.returncode != 0 or not p.stdout.strip():
        raise RuntimeError((p.stderr or p.stdout or "claude failed").strip()[-500:])
    t = re.sub(r"^```\w*\n|\n```$", "", p.stdout.strip()).strip()
    return re.sub(r"^-{3,}\s*\n|\n\s*-{3,}$", "", t).strip()


def json_array(text):
    i, j = text.find("["), text.rfind("]")
    if i == -1 or j <= i:
        raise ValueError("Claude gave no list back")
    return json.loads(text[i:j + 1], strict=False)  # models sometimes put raw newlines in strings


def job(fn, key=None):
    if key and any(j.get("key") == key and j["state"] == "running" for j in JOBS.values()):
        return next(k for k, j in JOBS.items() if j.get("key") == key and j["state"] == "running")
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"state": "running", "key": key}

    def run():
        threading.current_thread().jid = jid  # lets job_update() find this job
        try:
            JOBS[jid] = {"state": "done", "key": key, "id": fn()}
        except Exception as e:  # noqa: BLE001
            JOBS[jid] = {"state": "error", "key": key, "error": str(e)}
    threading.Thread(target=run, daemon=True).start()
    return jid


def job_update(**kw):
    """From inside a job: publish progress text or partial results to the polling page."""
    jid = getattr(threading.current_thread(), "jid", None)
    if jid in JOBS and JOBS[jid]["state"] == "running":
        JOBS[jid].update(kw)


def refresh_trends():
    items = json_array(claude(TRENDS_PROMPT.format(today=time.strftime("%Y-%m-%d")), web=True))
    items = [{"name": str(x.get("name", "")).strip(), "type": x.get("type", "")} for x in items
             if isinstance(x, dict) and x.get("name") and trend_ok(str(x.get("name")))]
    TRENDS.write_text(json.dumps({"updated": time.time(), "items": items[:15]}, ensure_ascii=False, indent=1))
    return "trends"


def trend_ok(name):
    low = name.lower()
    return not any(re.search(rf"\b{re.escape(w)}\b", low) for w in BLOCKED_TREND_WORDS)


def hidden_trends():
    return set(read_json(HIDDEN_TRENDS, []))


def visible_trends():
    hidden = {h.lower() for h in hidden_trends()} | {script_check.MAP.lower()}  # the map itself is never a trend
    return [x for x in read_json(TRENDS, {"items": []})["items"] if trend_ok(x["name"]) and x["name"].lower() not in hidden]


def trends_state():
    t = read_json(TRENDS, {"updated": 0, "items": []})
    t["items"] = visible_trends()
    running = next((k for k, j in JOBS.items() if j.get("key") == "trends" and j["state"] == "running"), None)
    return {"items": [dict(x, group=brainstorm.trend_type(x)) for x in t["items"]], "hidden": sorted(hidden_trends()), "updated": time.strftime("%d %b", time.localtime(t["updated"])) if t["updated"] else None, "job": running}


def visible_trend_names():
    return [x["name"] for x in visible_trends()]


def make_ideas(extra, format_name="pov", like_id=None, surprise=False):
    for _ in range(120):  # if the trends are being refreshed, wait for them first
        if not any(j.get("key") == "trends" and j["state"] == "running" for j in JOBS.values()):
            break
        time.sleep(2)
    with ILOCK:
        brainstorm.remember(ideas())  # everything on screen counts as shown
        like = next((i for i in ideas() if i["id"] == like_id), None) if like_id else None
    if like_id and not (like and like.get("fmt")):
        raise ValueError("this idea has no format tag (it is from before the format catalog)")
    meta = read_json(META, {})
    hist = {h.get("id"): h for h in brainstorm.history()}
    script_ideas = [hist[m["idea_id"]] for m in meta.values() if m.get("idea_id") in hist]  # ideas that became scripts
    now, batch = time.time(), uuid.uuid4().hex[:6]
    names = {f["id"]: f["name"] for f in brainstorm.catalog()["formats"]}

    def as_idea(c):
        return {"id": c.setdefault("idea_id", uuid.uuid4().hex[:8]), "title": c["title"], "noncha": c["noncha"],
                "premise": c["premise"], "punchline": c["punchline"], "fmt": c["format"],
                "fmt_name": c.get("fmt_name") or names.get(c["format"], c["format"]), "family": c["family"],
                "pattern": c["pattern"], "mechanic": c["mechanic"], "props": c["props"], "trend": c["trend"],
                "trend_type": c["trend_type"], "setting": c["setting"], "other": c["other"], "rank": c["rank"],
                "rank_of": c["rank_of"], "curiosity": c["curiosity"], "critique": c["critique"],
                "format": format_name, "created": now, "pinned": False, "batch": batch}
    partial = []

    def picked(c):  # show it right away: saved now, the final save below tidies up
        it = as_idea(c)
        partial.append(it["id"])
        with ILOCK:
            items = ideas()
            pinned = [i for i in items if i.get("pinned")]
            save_ideas(pinned + [it] + [i for i in items if not i.get("pinned")])
        job_update(picked=len(partial))

    chosen, report = brainstorm.run(claude, format_name, visible_trends(), extra, [SCRIPTS, DATA / "trash"],
                                    like=like, surprise=surprise, cast=cast_for_brainstorm(),
                                    progress=lambda t: job_update(progress=t), on_pick=picked, script_ideas=script_ideas)
    if not chosen:
        raise RuntimeError("no idea survived the checks; try again or change the direction")
    new = [as_idea(c) for c in chosen]
    with ILOCK:
        brainstorm.remember(new)
        old = ideas()
        pinned = [i for i in old if i.get("pinned")]
        pin_ids = {i["id"] for i in pinned}
        rest = [i for i in old if not i.get("pinned") and i.get("batch") != batch]  # drops picks that were replaced later
        save_ideas(pinned + [i for i in new if i["id"] not in pin_ids] + rest[:40])  # pinned, new batch, older (capped)
    return "ideas"


ILOCK = threading.Lock()


IDEA_DAYS = 7


def ideas():
    items = read_json(IDEAS, [])
    for i in items:  # older files had no ids
        i.setdefault("id", uuid.uuid4().hex[:8])
        i.setdefault("pinned", False)
    old = [i for i in items if not i["pinned"] and time.time() - i.get("created", time.time()) > IDEA_DAYS * 86400]
    if old:  # unpinned ideas older than a week disappear (they stay in the history)
        brainstorm.remember(old)
        items = [i for i in items if i not in old]
    return items


def save_ideas(items):
    IDEAS.write_text(json.dumps(items, ensure_ascii=False, indent=1))


def save(sid, text):
    (SCRIPTS / f"{sid}.md").write_text(text.rstrip() + "\n")


def title_of(text):
    m = re.search(r"(?:Title|Option 1):\s*(.+)", text)
    return (m.group(1) if m else text.strip().split("\n")[0]).split(" #")[0].strip()[:90]


# ------------------------------------------------------------------ SFX library

MLOCK = threading.Lock()
CUE = re.compile(r'^\s*\{.*"sfx"\s*:.*\}\s*$')
CUE_HEAD = "🔊 Audio track"


def sounds():
    return sfx_import.load_manifest()["sounds"]


def sound_list_for_prompt():
    return "\n".join(f"- {s['id']} [{','.join(t for t in s['tags'] if t != 'meme')}] {s['duration']:.1f}s" + (f" ({s['note']})" if s.get("note") else "")
                     for s in sounds()) or "(library is empty)"


def closest_sound(bad_id, lib):
    words = {w for w in re.split(r"[_\-\s]+", bad_id.lower()) if w and not w.isdigit() and w not in ("meme", "sfx")}
    best, score = None, 0
    for s in lib:
        have = set(re.split(r"[_\-]+", s["id"].lower())) | set(s["tags"])
        sc = len(words & have) + (0.5 if bad_id.split("_")[0] == s["id"].split("_")[0] else 0)
        if sc > score and len(words & have):
            best, score = s, sc
    return best


def parse_cues(text):
    cues = []
    for line in text.splitlines():
        if CUE.match(line):
            try:
                c = json.loads(line.strip())
                cues.append({"t": round(float(c.get("t", 0)), 2), "sfx": str(c.get("sfx", "")),
                             "vol": max(0.0, min(1.5, float(c.get("vol", 1.0)))), "note": str(c.get("note", ""))})
            except Exception:
                continue
    return cues


def validate_cues(text):
    """Only ids from the library: unknown ids become the closest match by tag, or are dropped. Rewrites the block."""
    lib = sounds()
    ids = {s["id"] for s in lib}
    warnings, fixed = [], []
    for c in parse_cues(text):
        if c["sfx"] not in ids:
            m = closest_sound(c["sfx"], lib)
            if m:
                warnings.append(f"{c['sfx']} is not in the library, used {m['id']}")
                c["sfx"] = m["id"]
            else:
                warnings.append(f"{c['sfx']} is not in the library, dropped")
                continue
        fixed.append(c)
    fixed.sort(key=lambda c: c["t"])
    body = [l for l in text.splitlines() if not CUE.match(l) and l.strip() != CUE_HEAD]
    while body and not body[-1].strip():
        body.pop()
    if fixed:
        body += ["", CUE_HEAD] + [json.dumps(c, ensure_ascii=False) for c in fixed]
    return "\n".join(body), warnings


def video_length(text, cues):
    ends = [float(x) for x in re.findall(r"Time:\s*[\d.]+\s*[-–]\s*([\d.]+)", text)]
    if ends:
        return max(ends)  # the last scene's end is the real length
    m = re.search(r"(?:Maximum )?[Vv]ideo length:\s*([\d.]+)", text)
    if m:
        return float(m.group(1))
    return max((c["t"] for c in cues), default=0) + 2


def render_track(sid, mark=True, out=None):
    text = (SCRIPTS / f"{sid}.md").read_text()
    cues = parse_cues(text)
    lib = {s["id"]: s for s in sounds()}
    cues = [c for c in cues if c["sfx"] in lib]
    if not cues:
        raise ValueError("this script has no audio track cues from the library")
    length = video_length(text, cues)
    out = out or DATA / "renders" / f"{sid}_sfx_track.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    parts = []
    for i, c in enumerate(cues):
        f = str(sfx_import.LIB_DIR / lib[c["sfx"]]["file"])
        ms = int(round(c["t"] * 1000))
        chain = f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={c['vol']}"
        if c["sfx"].startswith("sfx_bed_"):
            # beds (rain, wind, chatter...) loop until the end of the video and fade out
            rest = max(0.1, length - c["t"])
            fade = min(0.8, rest / 2)
            cmd += ["-stream_loop", "-1", "-i", f]
            chain += f",atrim=0:{rest:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={rest - fade:.3f}:d={fade:.3f}"
        else:
            cmd += ["-i", f]
        parts.append(f"{chain},adelay={ms}:all=1[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(cues)))
    parts.append(f"{mix}amix=inputs={len(cues)}:normalize=0:dropout_transition=0,apad=whole_dur={length},atrim=0:{length}[out]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[out]", "-ar", "48000", "-c:a", "pcm_s16le", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + (p.stderr or "").strip()[-300:])
    if mark:
        set_status(sid, "rendered")
    return sid


VOICE_PREFS = {"female": ["Flo (English (US))", "Sandy (English (US))", "Shelley (English (US))", "Samantha"],
               "male": ["Eddy (English (US))", "Reed (English (US))", "Rocko (English (US))", "Fred", "Albert"],
               "grandma": ["Grandma (English (US))"], "grandpa": ["Grandpa (English (US))"]}


def pick_voices(speakers):
    """One local macOS voice per speaker, guessed from the name (mom/sister = female...)."""
    out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    have = {l.split("  ")[0].strip() for l in out.splitlines() if "en_" in l}
    used, voices = set(), {}
    for sp in speakers:
        low = sp.lower()
        kind = ("grandma" if "grandma" in low else "grandpa" if "grandpa" in low else
                "female" if re.search(r"mom|mum|sister|girl|lady|aunt|teacher|grandma|she", low) else "male")
        pool = [v for v in VOICE_PREFS[kind] + VOICE_PREFS["male"] + VOICE_PREFS["female"] if v in have]
        v = next((v for v in pool if v not in used), pool[0] if pool else None)
        if v:
            used.add(v)
        voices[sp] = v
    return voices


def preview_track(sid):
    """The SFX track with every dialogue line spoken by a local macOS voice at its scene time, to check timing by ear."""
    if not shutil.which("say"):
        raise RuntimeError("no local text-to-speech found (the macOS 'say' command); preview is not available")
    import tempfile
    text = (SCRIPTS / f"{sid}.md").read_text()
    sc = script_check.scenes(text)
    lines = []
    for s in sc:
        body_lines = [d for d in script_check.DIALOGUE.finditer(s["body"])
                      if d.group(2).strip() and not d.group(2).strip().lower().startswith("(none")]
        for d in body_lines:
            said = re.sub(r"\([^)]*\)", " ", d.group(2)).strip().strip("“”\" ")
            lines.append({"t": s["start"] or 0, "speaker": (d.group(1) or "Noncha").strip(), "text": said})
    if not lines:
        raise ValueError("this script has no dialogue to speak")
    voices = pick_voices(list(dict.fromkeys(l["speaker"] for l in lines)))
    out = DATA / "renders" / f"{sid}_preview.wav"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        bed = tmp / "sfx.wav"
        try:
            render_track(sid, mark=False, out=bed)
        except ValueError:
            bed = None  # no sound cues: voices only
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        parts, n, at = [], 0, {}
        if bed:
            cmd += ["-i", str(bed)]
            parts.append("[0:a]volume=0.8[a0]")
            n = 1
        for i, l in enumerate(lines):
            f = tmp / f"line{i}.aiff"
            v = voices.get(l["speaker"])
            subprocess.run(["say", "-r", "150", "-o", str(f)] + (["-v", v] if v else []) + [l["text"]], check=True)
            start = max(l["t"], at.get(l["t"], l["t"]))  # two lines in one scene: the second starts after the first
            at[l["t"]] = start + sfx_import.duration(f) + 0.1
            cmd += ["-i", str(f)]
            parts.append(f"[{n}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={int(start * 1000)}:all=1[a{n}]")
            l["voice"], l["start"] = v, round(start, 2)
            n += 1
        parts.append("".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0:dropout_transition=0[out]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "[out]", "-ar", "48000", "-c:a", "pcm_s16le", str(out)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + (p.stderr or "").strip()[-300:])
    late = [l for l in lines if any(s["start"] is not None and s["start"] <= l["t"] < s["end"] and
                                    l["start"] + 0.01 > s["end"] for s in sc)]
    return {"sid": sid, "voices": voices, "late": [f"{l['speaker']}: “{l['text']}” starts after its scene ends" for l in late]}


def set_status(sid, status):
    st = read_json(STATUS, {})
    st[sid] = status
    STATUS.write_text(json.dumps(st, indent=1))


def sfx_add(line):
    src, tags, name = sfx_import.parse_line(line)
    with MLOCK:
        m = sfx_import.load_manifest()
        status, entry = sfx_import.import_one(m, src, tags, name)
        sfx_import.save_manifest(m)
    links = sfx_import.LINKS
    existing = links.read_text() if links.exists() else ""
    if not any(l.split("|")[0].strip() == src for l in existing.splitlines()):
        links.write_text(existing.rstrip("\n") + "\n" + line.strip() + "\n")
    return entry["id"]


def sfx_research(sid):
    with MLOCK:
        m = sfx_import.load_manifest()
        s = next(x for x in m["sounds"] if x["id"] == sid)
        if not s["source"].lower().startswith("search:"):
            raise ValueError("only sounds added with a search term can be searched again")
        status, entry = sfx_import.import_one(m, s["source"], s["tags"], None, force=True, skip=s.get("search_index", 0) + 1)
        sfx_import.save_manifest(m)
    return entry["id"]


def sfx_edit(sid, name, tags):
    with MLOCK:
        m = sfx_import.load_manifest()
        s = next((x for x in m["sounds"] if x["id"] == sid), None)
        if not s:
            raise KeyError(sid)
        prefix = s["category"] + "_" if s["category"] in ("meme", "sfx") else ""
        new_id = sfx_import.slugify(name) if name else sid
        if prefix and not new_id.startswith(prefix):
            new_id = prefix + new_id
        if new_id != sid:
            if any(x["id"] == new_id for x in m["sounds"]):
                raise ValueError(f"{new_id} already exists")
            old = sfx_import.LIB_DIR / s["file"]
            new = old.with_name(new_id + old.suffix)
            old.rename(new)
            s["file"] = new.relative_to(sfx_import.LIB_DIR).as_posix()
            s["id"] = new_id
            for f in SCRIPTS.glob("*.md"):  # keep existing scripts pointing at the sound
                t = f.read_text()
                if f'"{sid}"' in t:
                    f.write_text(t.replace(f'"{sid}"', f'"{new_id}"'))
        if isinstance(tags, str):
            tags = tags.split(",")
        if tags is not None:
            s["tags"] = sorted({t.strip().lower() for t in tags if t.strip()} | ({"meme"} if s["category"] == "meme" else set()))
        sfx_import.save_manifest(m)
        return s


def sfx_trim(sid):
    with MLOCK:
        m = sfx_import.load_manifest()
        s = next((x for x in m["sounds"] if x["id"] == sid), None)
        if not s:
            raise KeyError(sid)
        f = sfx_import.LIB_DIR / s["file"]
        before = s["duration"]
        orig = f.with_name(f"{f.stem}.orig{f.suffix}")
        if not orig.exists():  # keep the untouched file once, for "undo trim"
            shutil.copy2(f, orig)
        sfx_import.trim_silence(f)
        s["duration"] = sfx_import.duration(f)
        s["trimmed"] = True
        sfx_import.save_manifest(m)
        return {**s, "before": before}


def sfx_untrim(sid):
    with MLOCK:
        m = sfx_import.load_manifest()
        s = next((x for x in m["sounds"] if x["id"] == sid), None)
        if not s:
            raise KeyError(sid)
        f = sfx_import.LIB_DIR / s["file"]
        orig = f.with_name(f"{f.stem}.orig{f.suffix}")
        if not orig.exists():
            raise ValueError("there is no original to go back to")
        shutil.copy2(orig, f)
        orig.unlink()
        s["duration"] = sfx_import.duration(f)
        s.pop("trimmed", None)
        sfx_import.save_manifest(m)
        return s


def sfx_delete(sid):
    with MLOCK:
        m = sfx_import.load_manifest()
        s = next((x for x in m["sounds"] if x["id"] == sid), None)
        if not s:
            raise KeyError(sid)
        (sfx_import.LIB_DIR / s["file"]).unlink(missing_ok=True)
        m["sounds"].remove(s)
        sfx_import.save_manifest(m)

# ------------------------------------------------------------------ scripts


def validate(text):
    """The validator on its own (no model calls): the same checks generate/change run."""
    return script_check.check(text, [s["id"] for s in sounds()])[0]


def finish(text):
    """Fix sound ids, check the script, and do one repair pass with the model when dialogue does not fit."""
    text, sound_fixes = validate_cues(text)
    ids = [s["id"] for s in sounds()]
    warnings, fit = script_check.check(text, ids)
    if fit:
        try:
            fixed, more_fixes = validate_cues(script_check.strip_map(claude(REPAIR_PROMPT.format(script=text, warnings="\n".join("- " + x for x in warnings)))))
            w2, _ = script_check.check(fixed, ids)
            if len(w2) <= len(warnings):
                text, warnings, sound_fixes = fixed, w2, sound_fixes + more_fixes
                warnings = ["Note: dialogue timing was auto-repaired once"] + warnings
        except Exception as e:  # noqa: BLE001
            warnings.append(f"Auto-repair failed: {e}")
    return text, sound_fixes + warnings


def cast_text():
    return CAST.read_text() if CAST.exists() else (APP / "cast.default.md").read_text()


def cast_members():
    """[{name, look, voice, personality, catchphrase}] from the cast file (a name line, then '- key: value' lines)."""
    out = []
    for line in cast_text().splitlines():
        if not line.strip():
            continue
        m = re.match(r"\s*-\s*(\w+)\s*:\s*(.+)", line)
        if m and out:
            out[-1][m.group(1).lower()] = m.group(2).strip()
        elif not m:
            out.append({"name": line.strip().rstrip(":")})
    return out


def cast_for_brainstorm():
    return "\n".join(f"- {c['name']}: {c.get('personality', '')}" for c in cast_members()) or "- Noncha"


def cast_for_script():
    rows = [f" {c['name']}: {c.get('look', '')} · voice: {c.get('voice', '')}" +
            (f"   (personality: {c['personality']}" + (f"; catchphrase {c['catchphrase']}" if c.get("catchphrase") else "") + ")"
             if c.get("personality") else "") for c in cast_members()]
    return ("RECURRING CAST: when one of these characters is in the video, copy their look and voice EXACTLY into the Cast block "
            "(the part in brackets is only for you, do not copy it). Only invent a new character when the idea needs one, and mark it "
            "with \"(new)\" after the name in the Cast block, e.g. \" Lunch Lady (new): ...\". Dialogue lines use the name without \"(new)\".\n"
            + "\n".join(rows))


def find_idea(idea_id):
    if not idea_id:
        return None
    it = next((i for i in ideas() if i["id"] == idea_id), None)
    if not it:  # dismissed or cleared since: the history still has the key fields
        it = next((dict(h, fmt=h.get("format")) for h in brainstorm.history() if h.get("id") == idea_id), None)
    return it


def idea_brief(it):
    """The full brainstorm idea for the script prompt. The punchline is a hard requirement."""
    if not it:
        return ""
    cat = brainstorm.catalog()
    f = next((x for x in cat["formats"] if x["id"] == it.get("fmt")), None)
    trend = next((t for t in visible_trends() if t["name"] == it.get("trend")), None) if it.get("trend") else None
    rows = [f"Title: {it.get('title', '')}"]
    if f:
        rows.append(f"Comedy format: {f['name']}: {f['structure']}")
    for key, label in (("premise", "Premise"), ("punchline", "Punchline (the LAST shot must deliver exactly this; do not swap it for another joke)"),
                       ("noncha", "Noncha's role"), ("setting", "Setting"), ("other", "Main other character"), ("cast", "Cast")):
        if it.get(key):
            rows.append(f"{label}: {it[key] if isinstance(it[key], str) else ', '.join(it[key])}")
    if it.get("trend"):
        ty = brainstorm.trend_type(trend) if trend else "trend"
        rows.append(f"Trend: {it['trend']} ({ty}). " + {"game": "It is the SETTING or the game Noncha is playing, never a speaker.",
                                                         "event": "It is the timing or context.",
                                                         }.get(ty, "Something a character says or does once, naturally."))
    return "THE IDEA FROM THE BRAINSTORM (keep this premise and end on this punchline):\n" + "\n".join("- " + r for r in rows) + "\n\n"


EXTRAS = DATA / "extras"  # per script: alternative hooks and titles


def split_extras(text):
    """Script text and the extras JSON after ===EXTRAS=== (or {} when the model left it out)."""
    head, sep, tail = text.partition("===EXTRAS===")
    if not sep:
        return text.strip(), {}
    try:
        i, j = tail.find("{"), tail.rfind("}")
        ex = json.loads(tail[i:j + 1], strict=False)
    except Exception:
        ex = {}
    return head.strip(), ex if isinstance(ex, dict) else {}


def title_problems(t):
    tmp = f"Title: {t}\nDescription: x 💀 #roblox #robloxanimation\n"
    return [w for w in script_check.check(tmp, [])[0] if w.startswith("Title")]


def load_extras(sid):
    ex = read_json(EXTRAS / f"{sid}.json", {})
    for t in ex.get("titles", []):
        t["problems"] = title_problems(t.get("title", ""))
    return ex


def generate(idea, trend, format_name="pov", idea_id=None, loop=False):
    f = fmt(format_name)
    brief = idea_brief(find_idea(idea_id))
    text = claude(SCRIPT_PROMPT.format(rules=rules(), map_rule=script_check.MAP_RULE, cast=cast_for_script(), example=(APP / f["example"]).read_text(), format_rules=f["rules"], layout=LAYOUT,
                                       sound=SOUND_RULES.format(library=sound_list_for_prompt()),
                                       idea=brief + (("Notes from the user:\n" if brief else "") + idea.strip() if idea.strip() else
                                                     ("" if brief else "(pick something funny around the trend)")),
                                       trend=f"Trend to use: {trend}\n" if trend else "",
                                       loop=LOOP_RULE if loop else "", extras=EXTRAS_RULES))
    text, extras = split_extras(script_check.strip_map(text))
    text, warnings = finish(text)
    sid = time.strftime("%Y%m%d-%H%M%S")
    save(sid, text)
    if extras:
        EXTRAS.mkdir(exist_ok=True)
        (EXTRAS / f"{sid}.json").write_text(json.dumps(extras, ensure_ascii=False, indent=1))
    if idea_id:
        meta = read_json(META, {})
        meta[sid] = {"idea_id": idea_id}
        META.write_text(json.dumps(meta, indent=1))
    return {"sid": sid, "warnings": warnings}


def change(sid, instruction):
    text = claude(CHANGE_PROMPT.format(script=(SCRIPTS / f"{sid}.md").read_text(), rules=rules(),
                                       sound=SOUND_RULES.format(library=sound_list_for_prompt()), change=instruction,
                                       layout=LAYOUT, map_rule=script_check.MAP_RULE))
    text, warnings = finish(script_check.strip_map(text))
    save(sid, text)
    return {"sid": sid, "warnings": warnings}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, (str, bytes)):
            body = json.dumps(body, ensure_ascii=False)
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def ok_host(self):
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def sid(self):
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})", self.path)
        return m.group(1) if m and (SCRIPTS / f"{m.group(1)}.md").exists() else None

    def do_GET(self):
        if not self.ok_host():
            return self.send(403, {})
        p = self.path
        if p.split("?")[0] == "/":
            return self.send(200, (APP / "index.html").read_text(), "text/html")
        if p == "/favicon.ico":
            return self.send(204, b"")
        if p == "/api/trends":
            return self.send(200, trends_state())
        if p == "/api/ideas":
            with ILOCK:
                items = ideas()
                save_ideas(items)  # persist ids for old files
            return self.send(200, items)
        if p == "/api/rules":
            return self.send(200, rules(), "text/plain")
        if p == "/api/cast":
            return self.send(200, cast_text(), "text/plain")
        if p == "/api/scripts":
            fs = sorted(SCRIPTS.glob("*.md"), reverse=True)
            st = read_json(STATUS, {})
            ids = [x["id"] for x in sounds()]
            out = []
            for f in fs:
                t = f.read_text()
                cal = read_json(CALENDAR, {}).get(f.stem, {})
                out.append({"id": f.stem, "title": title_of(t), "status": st.get(f.stem, "written"),
                            "checks": len(script_check.check(t, ids)[0]), "posted": cal.get("posted", ""), "link": cal.get("link", "")})
            return self.send(200, out)
        if p == "/api/sfx":
            ss = sounds()
            return self.send(200, {"sounds": ss, "tags": sorted({t for x in ss for t in x["tags"]})})
        if p.startswith("/sfx/"):
            f = (sfx_import.LIB_DIR / p[len("/sfx/"):].split("?")[0]).resolve()
            if sfx_import.LIB_DIR.resolve() not in f.parents or not f.is_file():
                return self.send(404, {})
            return self.send(200, f.read_bytes(), "audio/mpeg")
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/(track|preview)", p.split("?")[0])
        wav = DATA / "renders" / (f"{m.group(1)}_sfx_track.wav" if m and m.group(2) == "track" else f"{m.group(1) if m else ''}_preview.wav")
        if m and wav.exists():
            data = wav.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Cache-Control", "no-store")
            if "inline=1" not in p:
                self.send_header("Content-Disposition", f'attachment; filename="{wav.name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/extras", p)
        if m:
            return self.send(200, load_extras(m.group(1)))
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/export", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            try:
                return self.send(200, script_check.export((SCRIPTS / f"{m.group(1)}.md").read_text()))
            except ValueError as e:
                return self.send(422, {"error": "The script can't be parsed cleanly", "problems": e.args[0]})
        if p.startswith("/api/jobs/"):
            return self.send(200, JOBS.get(p.rsplit("/", 1)[1], {"state": "error", "error": "unknown job"}))
        sid = self.sid()
        if sid:
            return self.send(200, (SCRIPTS / f"{sid}.md").read_text(), "text/plain")
        self.send(404, {})

    def do_POST(self):
        if not self.ok_host():
            return self.send(403, {})
        b, p = self.body(), self.path
        if p == "/api/generate":
            return self.send(200, {"job": job(lambda: generate(b.get("idea", ""), b.get("trend", ""), b.get("format", "pov"), b.get("idea_id"),
                                                                  bool(b.get("loop"))))})
        if p == "/api/trends":
            return self.send(200, {"job": job(refresh_trends, "trends")})
        if p == "/api/trends/unhide":
            name = (b.get("name") or "").strip()
            h = {x for x in hidden_trends() if x.lower() != name.lower()}
            HIDDEN_TRENDS.write_text(json.dumps(sorted(h), ensure_ascii=False, indent=1))
            return self.send(200, trends_state())
        if p == "/api/trends/hide":
            name = (b.get("name") or "").strip()
            if not name:
                return self.send(400, {"error": "no trend name"})
            h = hidden_trends() | {name}
            HIDDEN_TRENDS.write_text(json.dumps(sorted(h), ensure_ascii=False, indent=1))
            return self.send(200, trends_state())
        if p == "/api/ideas":
            return self.send(200, {"job": job(lambda: make_ideas(b.get("extra", ""), b.get("format", "pov"), b.get("like"),
                                                                 bool(b.get("surprise"))), "ideas")})
        if p == "/api/ideas/clear":
            with ILOCK:
                items = ideas()
                brainstorm.remember(items)
                save_ideas([i for i in items if i["pinned"]])
            return self.send(200, {"ok": True})
        if p == "/api/sfx":
            line = (b.get("line") or "").strip()
            if not line:
                return self.send(400, {"error": "empty"})
            return self.send(200, {"job": job(lambda: sfx_add(line))})
        m = re.fullmatch(r"/api/sfx/([a-z0-9_]+)/untrim", p)
        if m:
            try:
                return self.send(200, sfx_untrim(m.group(1)))
            except KeyError:
                return self.send(404, {"error": "unknown sound"})
            except Exception as e:
                return self.send(400, {"error": str(e)})
        m = re.fullmatch(r"/api/sfx/([a-z0-9_]+)/trim", p)
        if m:
            try:
                return self.send(200, sfx_trim(m.group(1)))
            except KeyError:
                return self.send(404, {"error": "unknown sound"})
            except Exception as e:
                return self.send(400, {"error": str(e)})
        m = re.fullmatch(r"/api/sfx/([a-z0-9_]+)/research", p)
        if m:
            return self.send(200, {"job": job(lambda: sfx_research(m.group(1)))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/validate", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            text = b.get("text") or (SCRIPTS / f"{m.group(1)}.md").read_text()
            return self.send(200, {"warnings": validate(text)})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/preview", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: preview_track(m.group(1)))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/render", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: render_track(m.group(1)))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/change", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: change(m.group(1), b.get("change", "")))})
        self.send(404, {})

    def do_PUT(self):
        if not self.ok_host():
            return self.send(403, {})
        if self.path == "/api/cast":
            text = self.body().get("text", "").strip()
            if text:
                CAST.write_text(text + "\n")
            elif CAST.exists():
                CAST.unlink()  # empty = back to the default cast
            return self.send(200, cast_text(), "text/plain")
        if self.path == "/api/rules":
            text = self.body().get("text", "").strip()
            if text:
                RULES.write_text(text + "\n")
            elif RULES.exists():
                RULES.unlink()  # empty = back to the default rules
            return self.send(200, rules(), "text/plain")
        m = re.fullmatch(r"/api/ideas/([a-f0-9]+)", self.path)
        if m:
            b = self.body()
            with ILOCK:
                items = ideas()
                it = next((i for i in items if i["id"] == m.group(1)), None)
                if not it:
                    return self.send(404, {"error": "idea not found"})
                it["pinned"] = bool(b.get("pinned"))
                items = [i for i in items if i["pinned"]] + [i for i in items if not i["pinned"]]
                save_ideas(items)
            return self.send(200, it)
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/status", self.path)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            b = self.body()
            if b.get("status") in STATUSES:
                set_status(m.group(1), b["status"])
            if "posted" in b or "link" in b:
                cal = read_json(CALENDAR, {})
                e = cal.setdefault(m.group(1), {})
                if "posted" in b:
                    e["posted"] = str(b["posted"] or "")[:10]
                if "link" in b:
                    link = str(b["link"] or "").strip()
                    if link and not re.match(r"https?://", link):
                        return self.send(400, {"error": "the link must start with http:// or https://"})
                    e["link"] = link
                CALENDAR.write_text(json.dumps(cal, indent=1))
            return self.send(200, {"ok": True})
        m = re.fullmatch(r"/api/sfx/([a-z0-9_]+)", self.path)
        if m:
            b = self.body()
            try:
                return self.send(200, sfx_edit(m.group(1), (b.get("name") or "").strip(), b.get("tags")))
            except (KeyError, ValueError, StopIteration) as e:
                return self.send(400, {"error": str(e)})
        sid = self.sid()
        if not sid:
            return self.send(404, {})
        save(sid, self.body().get("text", ""))
        self.send(200, {"ok": True})

    def do_DELETE(self):
        m = re.fullmatch(r"/api/ideas/([a-f0-9]+)", self.path)
        if m and self.ok_host():
            with ILOCK:
                items = ideas()
                gone = [i for i in items if i["id"] == m.group(1)]
                if not gone:
                    return self.send(404, {"error": "idea not found"})
                brainstorm.remember(gone, dismissed=True)  # dismissed = never suggest anything like this again
                save_ideas([i for i in items if i["id"] != m.group(1)])
            return self.send(200, {"ok": True})
        m = re.fullmatch(r"/api/sfx/([a-z0-9_]+)", self.path)
        if m and self.ok_host():
            try:
                sfx_delete(m.group(1))
                return self.send(200, {"ok": True})
            except KeyError:
                return self.send(404, {})
        sid = self.sid() if self.ok_host() else None
        if not sid:
            return self.send(404, {})
        trash = DATA / "trash"
        trash.mkdir(exist_ok=True)
        (SCRIPTS / f"{sid}.md").replace(trash / f"{sid}.md")
        self.send(200, {"ok": True})


if __name__ == "__main__":
    SCRIPTS.mkdir(parents=True, exist_ok=True)
    if time.time() - read_json(TRENDS, {"updated": 0})["updated"] > TRENDS_MAX_AGE:
        job(refresh_trends, "trends")
    print(f"Noncha POV Script Factory on http://127.0.0.1:{PORT}")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
