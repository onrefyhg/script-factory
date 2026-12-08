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
STATUS = DATA / "status.json"  # per script: "written" (default) or "rendered"
# terms that are not advertiser-friendly for a kids/teen channel (insults, slurs, sexual, drugs); checked as whole words
BLOCKED_TREND_WORDS = ["chud", "gyatt", "rizzler sex", "sigma male grindset", "goon", "gooning", "edging", "fanum tax sex",
                       "retard", "retarded", "simp", "incel", "porn", "nsfw", "sex", "sexy", "nude", "drug", "drugs", "weed",
                       "vape", "vaping", "bop", "bops", "cocaine", "kys", "suicide", "skibidi toilet rizz sex"]
RULES = DATA / "rules.md"
CLAUDE = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
PORT = 7790
TRENDS_MAX_AGE = 3 * 86400  # refresh automatically when older than 3 days

SCRIPT_PROMPT = """You write scripts for "Noncha", a YouTube Shorts channel with Roblox-style 3D animation (built in Roblox Studio).
Format: a POV comedy sketch about a relatable situation or a current trend. Short, punchy, a bit dumb, ends on one punchline.
Noncha is a boy (he/him).

The rules every video must follow:
{rules}
{format_rules}
{layout}

{sound}

Example of the layout and the humour (do not copy the story):
---
{example}
---

{trend}The idea:
{idea}
"""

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
    return json.loads(text[i:j + 1])


def job(fn, key=None):
    if key and any(j.get("key") == key and j["state"] == "running" for j in JOBS.values()):
        return next(k for k, j in JOBS.items() if j.get("key") == key and j["state"] == "running")
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"state": "running", "key": key}

    def run():
        try:
            JOBS[jid] = {"state": "done", "key": key, "id": fn()}
        except Exception as e:  # noqa: BLE001
            JOBS[jid] = {"state": "error", "key": key, "error": str(e)}
    threading.Thread(target=run, daemon=True).start()
    return jid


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
    hidden = {h.lower() for h in hidden_trends()}
    return [x for x in read_json(TRENDS, {"items": []})["items"] if trend_ok(x["name"]) and x["name"].lower() not in hidden]


def trends_state():
    t = read_json(TRENDS, {"updated": 0, "items": []})
    t["items"] = visible_trends()
    running = next((k for k, j in JOBS.items() if j.get("key") == "trends" and j["state"] == "running"), None)
    return {"items": t["items"], "updated": time.strftime("%d %b", time.localtime(t["updated"])) if t["updated"] else None, "job": running}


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
    chosen, report = brainstorm.run(claude, format_name, visible_trends(), extra, [SCRIPTS, DATA / "trash"],
                                    like=like, surprise=surprise)
    if not chosen:
        raise RuntimeError("no idea survived the checks; try again or change the direction")
    now, batch = time.time(), uuid.uuid4().hex[:6]
    new = [{"id": uuid.uuid4().hex[:8], "title": c["title"], "noncha": c["noncha"], "premise": c["premise"],
            "punchline": c["punchline"], "fmt": c["format"], "fmt_name": c["fmt_name"], "pattern": c["pattern"],
            "trend": c["trend"], "setting": c["setting"], "other": c["other"], "score": c["score"], "reason": c["reason"],
            "format": format_name, "created": now, "pinned": False, "batch": batch} for c in chosen]
    with ILOCK:
        brainstorm.remember(new)
        old = ideas()
        pinned = [i for i in old if i.get("pinned")]
        rest = [i for i in old if not i.get("pinned")]
        save_ideas(pinned + new + rest[:40])  # pinned first, then the new batch, then older ones (capped)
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
    return "\n".join(f"- {s['id']} [{','.join(t for t in s['tags'] if t != 'meme')}] {s['duration']:.1f}s" for s in sounds()) or "(library is empty)"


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
    m = re.search(r"Maximum video length:\s*([\d.]+)", text)
    if m:
        return float(m.group(1))
    return max((c["t"] for c in cues), default=0) + 2


def render_track(sid):
    text = (SCRIPTS / f"{sid}.md").read_text()
    cues = parse_cues(text)
    lib = {s["id"]: s for s in sounds()}
    cues = [c for c in cues if c["sfx"] in lib]
    if not cues:
        raise ValueError("this script has no audio track cues from the library")
    length = video_length(text, cues)
    out = DATA / "renders" / f"{sid}_sfx_track.wav"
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
    st = read_json(STATUS, {})
    st[sid] = "rendered"
    STATUS.write_text(json.dumps(st, indent=1))
    return sid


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
        sfx_import.trim_silence(f)
        s["duration"] = sfx_import.duration(f)
        sfx_import.save_manifest(m)
        return {**s, "before": before}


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


def finish(text):
    """Fix sound ids, check the script, and do one repair pass with the model when dialogue does not fit."""
    text, sound_fixes = validate_cues(text)
    ids = [s["id"] for s in sounds()]
    warnings, fit = script_check.check(text, ids)
    if fit:
        try:
            fixed, more_fixes = validate_cues(claude(REPAIR_PROMPT.format(script=text, warnings="\n".join("- " + x for x in warnings))))
            w2, _ = script_check.check(fixed, ids)
            if len(w2) <= len(warnings):
                text, warnings, sound_fixes = fixed, w2, sound_fixes + more_fixes
                warnings = ["Note: dialogue timing was auto-repaired once"] + warnings
        except Exception as e:  # noqa: BLE001
            warnings.append(f"Auto-repair failed: {e}")
    return text, sound_fixes + warnings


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


def generate(idea, trend, format_name="pov", idea_id=None):
    f = fmt(format_name)
    brief = idea_brief(find_idea(idea_id))
    text = claude(SCRIPT_PROMPT.format(rules=rules(), example=(APP / f["example"]).read_text(), format_rules=f["rules"], layout=LAYOUT,
                                       sound=SOUND_RULES.format(library=sound_list_for_prompt()),
                                       idea=brief + (("Notes from the user:\n" if brief else "") + idea.strip() if idea.strip() else
                                                     ("" if brief else "(pick something funny around the trend)")),
                                       trend=f"Trend to use: {trend}\n" if trend else ""))
    text, warnings = finish(text)
    sid = time.strftime("%Y%m%d-%H%M%S")
    save(sid, text)
    if idea_id:
        meta = read_json(META, {})
        meta[sid] = {"idea_id": idea_id}
        META.write_text(json.dumps(meta, indent=1))
    return {"sid": sid, "warnings": warnings}


def change(sid, instruction):
    text = claude(CHANGE_PROMPT.format(script=(SCRIPTS / f"{sid}.md").read_text(), rules=rules(),
                                       sound=SOUND_RULES.format(library=sound_list_for_prompt()), change=instruction,
                                       layout=LAYOUT))
    text, warnings = finish(text)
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
        if p == "/":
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
        if p == "/api/scripts":
            fs = sorted(SCRIPTS.glob("*.md"), reverse=True)
            st = read_json(STATUS, {})
            return self.send(200, [{"id": f.stem, "title": title_of(f.read_text()), "status": st.get(f.stem, "written")} for f in fs])
        if p == "/api/sfx":
            ss = sounds()
            return self.send(200, {"sounds": ss, "tags": sorted({t for x in ss for t in x["tags"]})})
        if p.startswith("/sfx/"):
            f = (sfx_import.LIB_DIR / p[len("/sfx/"):].split("?")[0]).resolve()
            if sfx_import.LIB_DIR.resolve() not in f.parents or not f.is_file():
                return self.send(404, {})
            return self.send(200, f.read_bytes(), "audio/mpeg")
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/track", p.split("?")[0])
        if m and (DATA / "renders" / f"{m.group(1)}_sfx_track.wav").exists():
            data = (DATA / "renders" / f"{m.group(1)}_sfx_track.wav").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Cache-Control", "no-store")
            if "inline=1" not in p:
                self.send_header("Content-Disposition", f'attachment; filename="{m.group(1)}_sfx_track.wav"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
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
            return self.send(200, {"job": job(lambda: generate(b.get("idea", ""), b.get("trend", ""), b.get("format", "pov"), b.get("idea_id")))})
        if p == "/api/trends":
            return self.send(200, {"job": job(refresh_trends, "trends")})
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
