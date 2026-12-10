"""Noncha POV Script Factory: trends of this week, idea brainstorm, and POV scripts in the house format.

Run: python3 server.py  (opens http://127.0.0.1:7790). Everything runs through the local `claude` CLI (no API costs).
"""
import json
import os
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
# data/calendar.json (the old Week tab) is left on disk but no longer read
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
{writing}
{format_rules}
{layout}

{cast}

{sound}

The layout (everything in <> is a placeholder: fill in your own story, scene names and sounds):
---
{example}
---
{beats}
{style}
{trend}The idea:
{idea}
{loop}
{extras}"""

WRITING_RULES = """WRITING RULES (they win over anything above that says otherwise, e.g. a longer maximum length):
- LENGTH: aim for 10-18 seconds. Hard maximum: 22 seconds. Cut setup, never the payoff.
- TIMING: the voices speak about 2 words per second (a 6-word line takes ~3 s, an 8-word line ~4 s). Make every scene with
  dialogue at least that long, plus any pause you write.
- The joke must NOT be guessable before the last 30% of the video: the first half only builds the wrong picture.
- At most 5 dialogue lines before the reveal/punchline. Every line pushes the misunderstanding or the reveal: no random lines,
  no side jokes, no small talk ("I'm just here for the ham" is a random line).
- AFTER the punchline: at most ONE short line, and it never explains what happened ("You took the machine." explains: cut it).
  In sus mode that one line is the re-sus ending.
- TITLE: never gives away the mechanic or the reveal. A sus title quotes the sus line WITHOUT the answer, e.g.
  "POV: Mom says 'he has to go tonight' 👂", never "POV: Mom deflates the reindeer".
- DESCRIPTION (comment bait): it ends with a question viewers WANT to answer in the comments, then one emoji and the hashtags,
  e.g. "Description: Three suspects, one missing gingerbread man. Who took the 4th bite? 👀 #roblox #robloxanimation".
- CHARACTERS FIT THE PLACE: every character needs a reason to be there. Mom/Dad/siblings are family, not store managers or
  teachers. If the setting needs a store worker, teacher, delivery person, etc., add that as a new role in the Cast, marked
  "(new)", or move the story home. A cast member keeps their cast-sheet role everywhere, also in the Title and Description
  (never "a manager" or "the teacher" for Mom).
- {catchphrase}"""

EXTRAS_RULES = """AFTER the script, write one line with exactly ===EXTRAS=== and then ONE JSON object (no other text after it):
{"pinned_comment": "a short comment the channel pins under the video to start replies (a question, a poll or a bold take; no spoilers of the reveal; max 15 words)",
 "hooks": [3 alternative openings, each different from your Scene 1: {"speaker": cast name, "line": "max 6 words", "shot": "camera + action of the first shot"}],
 "titles": [3 title options in different styles (a question, a bold claim, a situation): {"style": "...", "title": "POV: ... <one emoji> #roblox #robloxanimation"}]}"""

LOOP_RULE = """LOOP ENDING (whenever it fits): make the last shot cut seamlessly back into the first shot: end on the same framing,
position, lighting and sound that Scene 1 starts with, so the video loops without a visible cut (sus: after the re-sus line, cut back
into the first shot's framing). Describe that match in the last scene's Camera line. Add one overview line right under
" Video length:": " Loop: yes" when the video loops, or " Loop: no" when a loop doesn't fit."""

SOUND_RULES = """SOUND: sound effects make these videos fun for kids. You may ONLY use these sound ids (id [tags] length):
{library}
Guideline: a 15-second short gets 5-9 sound cues. Use at most 2-3 "meme_" sounds and save them
for punchlines and big reactions. Use whoosh/pop/swish/ui sounds ("sfx_" ids) for transitions, camera moves and text.
End the script with this block, one cue per line, t = seconds from the start of the video, vol 0.0-1.0:
🔊 Audio track
{{"t": 0.0, "sfx": "sfx_whoosh_1", "vol": 0.8, "note": "camera bump"}}
{{"t": 1.2, "sfx": "meme_<pick one from the list>", "vol": 1.0, "note": "the big moment"}}"""

LAYOUT = """Use EXACTLY this layout (same headings, same order):
- Short Overview has a "Cast:" block: one indented line per character, "Name: one-line look · voice: voice description".
  Noncha is always in it. Every character who speaks must be in the Cast.
- The overview line " Video length: <n> seconds" is the ACTUAL length: exactly the end time of the last scene.
- Every scene has an " FOV: <number>" line right after its Camera line (Roblox Studio needs it), e.g. " FOV: 45".
- The overview has a " Loop: yes" or " Loop: no" line right under " Video length:" (always, also when it doesn't loop).
- Every scene has " Time: <start>-<end>s" right under the heading, then " Beat: <beat id>" when a STRUCTURE is given. Scenes are back to back from 0.0s with no gaps or overlaps.
- Every dialogue line names the speaker: " Dialogue (Noncha): “...”" or " Dialogue (Dad): “...”". A silent scene: " Dialogue: (none)".
  If two characters talk in one scene, write two Dialogue lines.
- Timing: people speak about 2.5 words per second. Give every scene enough time for its words (plus any pause it describes).
- " Sound: <sound ids>" after Tone in every scene, and the audio track block at the very end (see SOUND below).
Output only the script, nothing before or after it."""

REPAIR_PROMPT = """Here is a draft script for the Noncha channel:
---
{script}
---
A quality scan found these problems (repair round {round} of {rounds}):
{failures}

EVERY check below must pass after your fix, not only the failed ones. These PASS now and must STILL pass (do not break them):
{passing}
In particular: when you add words to a line, give its scene more time (about 2.5 words per second) and shift every later
scene and its audio cues; keep the total at most 22 s.

Fix the problems. Do not rewrite scenes, lines, names or sounds that are not involved. Keep the exact layout: the same
headings, the Time / Camera / FOV / Character / Dialogue / Tone / Beat / Sound lines, the Cast block and the 🔊 Audio track.
How to fix the usual ones:
- dialogue does not fit: cut words, or give the scene more time and shift the later scenes AND their audio cues (max 22 s total).
- audio track: every sound on a scene's Sound line needs a cue inside that scene's time; every cue's sound must be on the
  Sound line of the scene it plays in. Only use sound ids from the list below.
- cast: copy the look and voice of a recurring character EXACTLY from the cast bible below.
- "Video length:" is the end time of the last scene.
- missing FOV: add " FOV: <number>" right after the Camera line of that scene. Missing Loop line: add " Loop: yes" or " Loop: no"
  right under " Video length:".
- a character in a job the cast sheet doesn't give them (Mom as "the manager" or the teacher): keep the character as they are
  (fix the description/title/scene), or add a new side character marked "(new)" in the Cast for that job.
{map_rule}
{writing}

{context}
Output only the full fixed script, nothing before or after it."""

JUDGE_PROMPT = """You check one script for "Noncha", a YouTube Shorts channel: Roblox-style 3D POV comedy for kids and teens
(8-15, adults watch too). {idea_block}
The script:
---
{script}
---
Answer every question below. Be fair: a script that does what is asked passes even when the joke is simple. Fail only for a real
problem, and then say exactly where (scene number) and what to change, in one sentence.
{questions}
Also write "premise" (one sentence: the situation) and "payoff" (3-6 words: what the {payoff_shot} shows, e.g. "Dad exposed by a badge").
Return ONLY one JSON object with these keys: {keys}, "premise", "payoff". Each check is {{"ok": true or false, "detail": "..."}}."""

GUESS_PROMPT = """Below is ONLY the first half of a short comedy video: what the viewer sees and hears, in order. The rest is cut off.
---
{half}
---
What is really going on? What will the ending reveal? Commit to exactly ONE specific guess (one thing, no lists, no "or",
no hedging) in one short sentence. Return only that sentence."""

JUDGE_QUESTIONS = {
    "safe": '"safe": no real brands or companies, no real people (celebrities, streamers, politicians), nothing sexual (no innuendo either), '
            'no drugs or alcohol, no gore, no slurs. Light dark humour about pets, objects, food and family is fine; "sus" only by '
            'implication. Roblox and Roblox games are fine.',
    "follows_idea": '"follows_idea": {follows_q}',
    "joke": '"joke" (strict): the punchline is clear without any explanation, and a 12-year-old gets it on the first watch.',
    "no_explain": '"no_explain": after the punchline/reveal there is at most ONE short line, and nothing explains what just happened '
                  '(e.g. "You took the machine." after we SAW him take it is explaining).{resus_ok}',
    "title_spoil": '"title_spoil": ok=true when the Title does NOT give away the mechanic or the reveal (a title that quotes the '
                   'suspicious line is good; a title that names the innocent truth or the twist fails).',
    "early_guess": '"early_guess": a viewer who saw only the FIRST HALF guessed: “{guess}”. ok=true when that guess does NOT name the '
                   'actual reveal of this script (a wrong or vague guess passes; a guess that gets the reveal right fails). Quote the '
                   'guess in the detail.',
    "hook_sus": '"hook_sus": the FIRST dialogue line, on its own and out of context, sounds suspicious, dark or alarming (a kid would '
                'go "WAIT WHAT"), and it has at most 8 words.',
    "resus": '"resus": (asked separately: hook and re-sus side by side)',
    "sus_dark": '"sus_dark": the sus lines (hook and escalation), out of context, sound like the darkest possible thing: murder, someone '
                'gone, disappearing, burying, getting rid of someone, hiding evidence. Mildly odd or just weird fails; say which line.',
    "hard_limits": '"hard_limits": nothing breaks these limits: dark means death, gone, buried, deleted, hidden, NOT pain, torture or abuse (no screaming or crying victim, no "he screams when I touch him", no restraining or tying someone up, no "stop fighting", nobody hurt on purpose); no blood or gore and no violence SHOWN on screen (it may only SOUND dark); nothing sexual, no innuendo; no suicide or self-harm references; no real weapons used on people; no harm to kids shown; nothing a kid could copy that is dangerous (no kids in car trunks, fridges, dryers or boxes, no fire, no roofs, no climbing out of windows); advertiser-friendly.'
                   ' Dark-sounding lines are fine; only what is SHOWN or what a kid could copy counts.',
    "resus_visible": '"resus_visible": the re-sus payoff is VISIBLE on screen, not only spoken: the Character/Camera lines of the last '
                     'scene show the thing that makes it sus again in concrete detail (e.g. a bigger gingerbread man that visibly looks like '
                     'Noncha: white icing hair, sunglasses, blue sweater). A re-sus that is only a line of dialogue fails.',
    "consistency": '"consistency": details in the reveal match the setup exactly: counts, names, objects, who was there (e.g. 4 bite '
                   'marks with only 3 suspects fails). Say which detail does not match.',
    "fits_setting": '"fits_setting": every character has a believable reason to be in this setting AND keeps the role the cast sheet '
                    'gives them. Family members are family: Mom is not a store manager, a teacher or a nurse, and she is not alone in a '
                    'classroom after school; the Title, Description and scene lines must not call a cast member by a job they do not have '
                    '(e.g. "a manager who stays very calm" when that manager is Mom). If the place needs a store worker, teacher, delivery '
                    'person etc., that must be a separate role marked "(new)" in the Cast, or the story must move home. Say which character '
                    'does not fit and why.',
    "hindsight": '"hindsight": every suspicious line is 100% innocent once you know the truth: rewatching, each line fits the innocent '
                 'version exactly (no line that only makes sense in the dark version).',
}


CHANGE_PROMPT = """Here is a script for the Noncha channel:
---
{script}
---
The rules every video must follow:
{rules}
{map_rule}
{writing}

{sound}

Change it like this: {change}
Keep everything that already works.
{layout}"""

TRENDS_PROMPT = """Today is {today}. Use web search to find what is trending THIS WEEK with kids and teens:
Roblox games, memes, slang, viral moments, and holidays or events coming up.
Only keep terms that are advertiser-friendly for a channel watched by kids and teens: leave out slurs and insults
(for example "chud"), anything sexual or suggestive, drugs, vaping, self-harm, violence and real-person drama.
Return ONLY a JSON array of max 15 objects {{"name": short name, "type": "game|meme|slang|event|moment"}}. No other text."""

SUS_RULES = """MODE: SUS: a dark misunderstanding, an innocent reveal, then it turns sus again. 10-18 seconds, 5-8 scenes.
Noncha overhears or sees something that sounds terrible out of context. The viewer must believe the dark version until the reveal.
MANDATORY BEATS, in this order (the STRUCTURE below has the details for this format):
1. hook (0-2 s): the most suspicious line of the video, out of context, max 8 words, heard or seen by Noncha. It is the FIRST line.
2. reaction (about 1 s): Noncha reacts. Shoot it DIFFERENTLY from the last scripts (see VARIETY): a slow push-in, a whip pan, his
   shaky POV, a wide hold where only he stops, a dutch angle, or a snap zoom. A sting is optional. No words, or one tiny gasp.
3. escalation (1-2 beats): each line or sound worse than the last. Show only what Noncha sees or hears; never show the viewer the
   innocent thing early, no hints, no winks.
4. acts (OPTIONAL): Noncha does something: runs, plays hero, hides, or "calls the police" on a toy phone. Many scripts are
   stronger without it: a second escalation, or Noncha just watching frozen, is fine.
5. reveal: the innocent truth in ONE shot. Nobody explains it; the picture says it all. The big meme sound may sit here OR wait for
   the re-sus (a reveal in dead silence, then the big sound on the last line, is a strong variation).
6. resus (the last 1-2 s): one short line or image that makes it suspicious all over again, then a hard cut.
ALWAYS DARK / EXTREME: every sus line must sound like the darkest possible thing out of context: someone "gone",
disappearing, "getting rid of him", burying, "he won't wake up", "deleting him tonight", hiding evidence, cleaning up. Adults say
it calmly, deadpan, which makes it worse. Mildly odd is a failure.
DARK MEANS: death, someone gone, disappearing, hiding, getting rid of, burying, "he won't wake up", deleting, evidence.
NOT pain, torture or abuse: never "he screams when I touch him", "nobody can hear him scream", crying, begging, restraining or
tying someone up, someone struggling or "stop fighting", hurting someone on purpose.
STAGING leans creepy but VARIES (see VARIETY): silhouettes behind doors, slow push-ins, silence before a sting, total dark with a
flashlight, cold blue light, TV glow, or normal daylight played completely deadpan; Noncha's reaction changes every video.
ESCALATION: each line darker than the last. The RE-SUS ending is darker than the hook (e.g. "Now do the one for Noncha.", "Next.").
HARD LIMITS (never break these, however dark it sounds): no blood or gore and no violence SHOWN on screen (it may only SOUND
dark); nothing sexual, no innuendo; no suicide or self-harm references; no real weapons used on people; no harm to kids shown;
nothing a kid could copy that is dangerous (no kids in car trunks, fridges, dryers or boxes, no fire, no roofs, no climbing out of
windows); advertiser-friendly.
HINDSIGHT: every overheard line must be 100% innocent once you know the truth: rewatching, each line fits the innocent version exactly."""

FORMATS = {
    "pov": {"example": "layout_template.md", "rules": ""},
    "sus": {"example": "layout_template.md", "rules": SUS_RULES},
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


FAST_MODEL = "haiku"    # simple yes/no checks
FAST_CHECKS = ("title_spoil", "no_explain")  # title, explain-after-punchline (hook length + catchphrase are code checks)
BRAINSTORM_MODEL = "sonnet"  # ideas are cheap: one fast call
STRONG_MODEL = ""       # writing, tournament, joke and not-guessable checks: the CLI's default model
CLI_FLAGS = ["--strict-mcp-config", "--disable-slash-commands"]  # no MCP servers or skills: faster start


def claude_cmd(prompt, web=False, model=None, stream=False, effort=None):
    cmd = [CLAUDE, "-p", prompt] + CLI_FLAGS + (["--effort", effort] if effort else [])
    cmd += ["--output-format", "stream-json", "--verbose", "--include-partial-messages"] if stream else ["--output-format", "text"]
    cmd += ["--allowedTools", "WebSearch"] if web else ["--tools", ""]
    if model:
        cmd += ["--model", model]
    return cmd


def clean_reply(text):
    t = re.sub(r"^```\w*\n|\n```$", "", text.strip()).strip()
    return re.sub(r"^-{3,}\s*\n|\n\s*-{3,}$", "", t).strip()


def claude(prompt, web=False, model=None, tries=3, effort=None):
    """One model call through the CLI. A failed call (nonzero exit / empty answer) is retried: one hiccup
    must not throw away minutes of work. The error keeps the exit code and the end of stdout, not only stderr
    (stderr usually only holds the sign-in expiry warning)."""
    err = ""
    for k in range(tries):
        cancelled()
        p = subprocess.run(claude_cmd(prompt, web, model, effort=effort), cwd=str(DATA), capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
        if p.returncode == 0 and p.stdout.strip():
            return clean_reply(p.stdout)
        stderr = "\n".join(l for l in (p.stderr or "").splitlines() if "sign-in ends" not in l and "claude auth login" not in l)
        err = f"claude exit {p.returncode}: {(stderr or p.stdout or 'no answer').strip()[-400:]}"
        gate_log(f"cli retry {k + 1}/{tries}: {err}")
        time.sleep(3 * (k + 1))
    raise RuntimeError(err)


def claude_stream(prompt, on_line, model=None, effort=None):
    """Streams the answer and calls on_line(line) for every complete line as it arrives. Returns the full text."""
    for k in range(2):
        p = subprocess.Popen(claude_cmd(prompt, model=model, stream=True, effort=effort), cwd=str(DATA), stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, text=True)
        buf, full = "", ""
        for raw in p.stdout:
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            if ev.get("type") == "stream_event":
                d = (ev.get("event") or {}).get("delta") or {}
                if d.get("type") == "text_delta":
                    buf += d.get("text", "")
                    full += d.get("text", "")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        on_line(line)
        p.wait()
        if buf.strip():
            on_line(buf)
        if full.strip():
            return full
        time.sleep(3)
    raise RuntimeError("claude gave no answer (twice)")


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
        threading.current_thread().jid = jid  # lets job_update() find this job and cancelled() see a cancel
        try:
            JOBS[jid] = {"state": "done", "key": key, "id": fn()}
        except Exception as e:  # noqa: BLE001
            JOBS[jid] = {"state": "error", "key": key, "error": str(e)}
    threading.Thread(target=run, daemon=True).start()
    return jid


class Cancelled(Exception):
    pass


def cancelled():
    """Raises Cancelled when the page cancelled this job (checked between model calls)."""
    jid = getattr(threading.current_thread(), "jid", None)
    if jid in JOBS and JOBS[jid].get("cancel"):
        raise Cancelled("cancelled")


def gate_log(line):
    """Failures of the gate go to a server log file only (data/logs/gate.log), never to the page."""
    d = DATA / "logs"
    d.mkdir(exist_ok=True)
    with open(d / "gate.log", "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line.replace("\n", " ") + "\n")


def job_update(**kw):
    """From inside a job: publish progress text or partial results to the polling page (and to the queue item)."""
    q = getattr(threading.current_thread(), "qitem", None)
    if q is not None and isinstance(kw.get("scan"), dict) and kw["scan"].get("phase") in PHASE_STATE \
            and kw["scan"]["phase"] != q.get("phase"):
        queue_phase(q, kw["scan"]["phase"])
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


def variety_text(sid=None):
    """What the last scripts already used, for the writer and the brainstorm: do something else."""
    r = recent_features(sid)
    if not r:
        return ""
    used = lambda k, n: ", ".join(dict.fromkeys(x.get(k) for x in r[:n] if x.get(k))) or "-"
    from collections import Counter
    often = lambda k: ", ".join(f"{v} {c}×" for v, c in Counter(x.get(k) for x in r if x.get(k)).most_common(4)) or "-"
    return ("VARIETY (the last scripts already used these; do something ELSE):\n"
            f"- main other character of the last 2: {used('other', 2)} (rotate: Dad, Mom, Big Sister, Little Brother, Best Friend, or a new role)\n"
            f"- reaction gags of the last 3: {used('reaction', 3)} (others: drink spills, snack drops, hides behind something, slowly backs away, phone falls…)\n"
            f"- light moods of the last 2: {used('mood', 2)}" + (", with sfx_bed_drone" if any(x["drone"] for x in r[:2]) else "")
            + " (others: total dark + flashlight, cold blue, normal daylight played deadpan, TV glow, silence)\n"
            f"- Noncha's action of the last 2: {used('acts', 2)} (others: hero rescue, toy-phone police call, runs away, sets a trap, joins in, hides)\n"
            f"- title emoji of the last 2: {used('emoji', 2)}\n"
            f"- reaction SHOTS of the last 2: {used('reaction_shot', 2)} (others: slow push-in, whip pan, his shaky POV, wide hold, dutch angle)\n"
            f"- REVEAL sounds of the last 3: {used('reveal_sfx', 3)}: use a different one (or a silent reveal + the big sound on the re-sus)\n"
            f"- RE-SUS sounds of the last 2: {used('resus_sfx', 2)}: use a different one\n"
            f"- reveal / re-sus sounds of the last 10 (the more often, the more tired): {often('reveal_sfx')} / {often('resus_sfx')}\n"
            f"- structure of the last 3: {used('shape', 3)}: vary it (skip Noncha's action, two escalations, big sound on the re-sus)\n"
            "- “nobody” (nobody can know / will notice / can hear…) at most ONCE per script"
            + (", and NOT in the hook (a recent hook used it)" if any(x["hook_nobody"] for x in r[:3]) else "") + ".")


def wait_for_trends():
    for _ in range(120):  # if the trends are being refreshed, wait for them first
        if not any(j.get("key") == "trends" and j["state"] == "running" for j in JOBS.values()):
            break
        time.sleep(2)


def as_idea(c, batch, now, format_name="sus"):
    names = {f["id"]: f["name"] for f in brainstorm.catalog()["formats"]}
    return {"id": c.setdefault("idea_id", uuid.uuid4().hex[:8]), "title": c["title"], "noncha": c["noncha"],
            "premise": c["premise"], "punchline": c["punchline"], "payoff": c.get("payoff", ""), "sus_beat": c.get("sus_beat", ""),
            **({k: c[k] for k in ("sus_line", "sus_who", "sus_where", "escalation", "resus", "situation", "hint") if c.get(k)}),
            "fmt": c["format"],
            "fmt_name": c.get("fmt_name") or names.get(c["format"], c["format"]), "family": c["family"],
            "pattern": c["pattern"], "mechanic": c["mechanic"], "props": c["props"], "trend": c["trend"],
            "trend_type": c["trend_type"], "setting": c["setting"], "other": c["other"], "rank": c["rank"],
            "rank_of": c["rank_of"], "curiosity": c["curiosity"], "critique": c["critique"],
            "format": format_name, "created": now, "pinned": False, "batch": batch}


def make_ideas(extra, format_name="sus", like_id=None, surprise=False):
    """'New ideas': a fresh batch of IDEA_SHOW that replaces the ones on screen (they stay in the history for the no-repeat
    check). Every idea that passes is saved at once, in arrival order, so the page fills its cards one by one."""
    wait_for_trends()
    with ILOCK:
        brainstorm.remember(ideas())  # everything on screen counts as shown
        like = next((i for i in ideas() if i["id"] == like_id), None) if like_id else None
        if not like:
            save_ideas([])  # a new batch never shows old ideas: the screen is empty until the new ones are picked
    if like_id and not (like and like.get("fmt")):
        raise ValueError("this idea has no format tag (it is from before the format catalog)")
    meta = read_json(META, {})
    hist = {h.get("id"): h for h in brainstorm.history()}
    script_ideas = [hist[m["idea_id"]] for m in meta.values() if m.get("idea_id") in hist]  # ideas that became scripts
    now, batch = time.time(), uuid.uuid4().hex[:6]
    partial = []

    def picked(c):  # show it right away: saved now, the final save below tidies up
        it = as_idea(c, batch, now, format_name)
        partial.append(it)
        ids = {x["id"] for x in partial}
        with ILOCK:
            save_ideas(prune_ideas(partial + [i for i in ideas() if i["id"] not in ids]))
        job_update(picked=len(partial), ids=[x["id"] for x in partial])

    def received(n):
        job_update(received=n)

    def stream(prompt, on_line):
        return claude_stream(prompt, on_line, model=BRAINSTORM_MODEL, effort="low")
    if like:  # "more like this" keeps the old ranked path (no longer in the page)
        chosen, report = brainstorm.run(claude, format_name, visible_trends(), extra, [SCRIPTS, DATA / "trash", DATA / "archive"],
                                        like=like, cast=cast_for_brainstorm(), on_pick=picked, script_ideas=script_ideas,
                                        taste=taste_text())
    else:
        chosen, report = brainstorm.fast_run(stream, visible_trends(), extra, [SCRIPTS, DATA / "trash", DATA / "archive"],
                                             cast=cast_for_brainstorm(), taste=taste_text(), variety=variety_text(),
                                             on_pick=picked, banned=script_check.banned_words, target=IDEA_SHOW, progress=received)
    if not chosen:
        raise RuntimeError("no idea survived the checks; try again or change the direction")
    new = [as_idea(c, batch, now, format_name) for c in chosen]
    with ILOCK:
        brainstorm.remember(new)
        brainstorm.remember(ideas())  # the old screen: already shown, kept in the history only
        save_ideas(new[:IDEA_SHOW])   # fewer than IDEA_SHOW passed: the page shows empty spots with a ↻ to fill them
    return "ideas"


REPLACE_LOCK = threading.Lock()


def replace_idea(idea_id=None, extra=""):
    """The ↻ on one card (or on an empty spot, idea_id None): one new idea that differs from the other ideas on screen.
    One at a time: a second ↻ waits, then sees the first one's new idea as a neighbour."""
    wait_for_trends()
    with REPLACE_LOCK:
        with ILOCK:
            shown = ideas()[:IDEA_SHOW]
        old = next((i for i in shown if i["id"] == idea_id), None) if idea_id else None
        if idea_id and not old:
            raise ValueError("this idea is no longer on screen")
        if not idea_id and len(shown) >= IDEA_SHOW:
            raise ValueError("there is no empty spot")
        others = [i for i in shown if i["id"] != idea_id]

        def stream(prompt, on_line):
            return claude_stream(prompt, on_line, model=BRAINSTORM_MODEL, effort="low")
        if old:
            with ILOCK:
                brainstorm.remember([old])  # shown, not dismissed
        chosen, report = brainstorm.fast_run(stream, visible_trends(), extra, [SCRIPTS, DATA / "trash", DATA / "archive"],
                                             cast=cast_for_brainstorm(), taste=taste_text(), variety=variety_text(),
                                             banned=script_check.banned_words, target=1, keep=others)
        if not chosen:
            raise RuntimeError("no new idea passed the checks; try again")
        it = as_idea(chosen[0], (old or {}).get("batch") or uuid.uuid4().hex[:6], time.time())
        with ILOCK:
            items = ideas()
            at = next((k for k, i in enumerate(items) if i["id"] == idea_id), len(items)) if idea_id else len(items)
            items = [i for i in items if i["id"] != idea_id]
            items.insert(min(at, len(items)), it)
            brainstorm.remember([it])
            save_ideas(prune_ideas(items))
        return it["id"]


ILOCK = threading.Lock()

# ---------------------------------------------------------------- the writing queue (only ideas the user ticked)
QUEUE = []    # [{qid, idea_id, title, state: waiting|writing|checking|repairing|done|failed, sid, message, phases, ...}]
QLOCK = threading.Lock()
QWAKE = threading.Event()
QUEUE_WORKERS = 2  # scripts written at the same time
PHASE_STATE = {"variants": "writing", "ranking": "writing", "writing": "writing", "changing": "writing",
               "checking": "checking", "repairing": "repairing"}


def enqueue(it, direction=""):
    with QLOCK:
        if any(q["idea_id"] == it["id"] and q["state"] not in ("done", "failed") for q in QUEUE):
            return
        QUEUE.append({"qid": uuid.uuid4().hex[:8], "idea_id": it["id"], "title": it["title"], "direction": direction,
                      "state": "waiting", "sid": None, "message": "", "at": time.time(), "phases": {}})
    QWAKE.set()


def queue_phase(q, phase):
    """Time per phase (variants, ranking, checking, repairing) for the queue item and the report."""
    now = time.time()
    if q.get("phase"):
        q["phases"][q["phase"]] = round(q["phases"].get(q["phase"], 0) + now - q["phase_at"], 1)
    q["phase"], q["phase_at"] = phase, now
    if phase in PHASE_STATE:
        q["state"] = PHASE_STATE[phase]


def queue_worker():
    """Takes the next waiting item and writes it through the full gate. QUEUE_WORKERS of these run at once."""
    while True:
        with QLOCK:
            q = next((x for x in QUEUE if x["state"] == "waiting"), None)
            if q:
                q.update(state="writing", started=time.time())
        if not q:
            QWAKE.wait(30)
            QWAKE.clear()
            continue
        threading.current_thread().qitem = q
        try:
            r = generate("", "", "sus", q["idea_id"], direction=q.get("direction", ""))
            queue_phase(q, None)
            q.update(state="done" if r["saved"] else "failed", sid=r.get("sid"), message=r.get("message", ""),
                     seconds=r.get("seconds"), attempts=r.get("attempts"), finished=time.time())
        except Exception as e:  # noqa: BLE001
            queue_phase(q, None)
            q.update(state="failed", message=FAIL_WRITE, finished=time.time())
            gate_log(f"queue: {q['title']}: {str(e)[:200]}")
        threading.current_thread().qitem = None
        gate_log(f"queue: {q['title']}: {q['state']} in {round(time.time() - q['started'])}s, phases {q['phases']}")




def ideas():
    try:
        items = json.loads(IDEAS.read_text()) if IDEAS.exists() else []
    except ValueError:  # unreadable: never treat it as "no ideas" (that would overwrite the file with an empty list)
        raise RuntimeError("ideas.json could not be read; nothing was changed")
    for i in items:  # older files had no ids
        i.setdefault("id", uuid.uuid4().hex[:8])
        i.setdefault("pinned", False)
    return items  # only what is on screen (max IDEA_SHOW, no expiry): everything older lives in the history


def write_atomic(p, text):
    """Write to a temp file, then rename: a reader never sees a half-written file."""
    tmp = p.with_name(p.name + f".{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(text)
    os.replace(tmp, p)


def save_ideas(items):
    write_atomic(IDEAS, json.dumps(items, ensure_ascii=False, indent=1))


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
    """The sounds the writer may use: everything except sounds flagged “check” (script_check.flagged)."""
    return "\n".join(f"- {s['id']} [{','.join(t for t in s['tags'] if t != 'meme')}] {s['duration']:.1f}s" + (f" ({s['note']})" if s.get("note") else "")
                     for s in sounds() if not script_check.flagged(s)) or "(library is empty)"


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


TTS_CACHE = DATA / "tts_cache.json"  # "voice|line" -> seconds, measured with the preview voices
TTS_LOCK = threading.Lock()


def speech_seconds(text):
    """Real spoken length per scene {scene n: seconds}, measured with the same local voices as "Preview with voices"
    (cached per line). None when local speech is not available: the checks then use the 2.5 words/s estimate."""
    if not shutil.which("say"):
        return None
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    sc = script_check.scenes(text)
    lines = [(s["n"], (d.group(1) or "Noncha").strip(), re.sub(r"\([^)]*\)", " ", d.group(2)).strip().strip("“”\" "))
             for s in sc for d in script_check.DIALOGUE.finditer(s["body"])
             if d.group(2).strip() and not d.group(2).strip().lower().startswith("(none")]
    if not lines:
        return {}
    try:
        voices = pick_voices(list(dict.fromkeys(sp for _, sp, _ in lines)))
        cache = read_json(TTS_CACHE, {})

        def measure(line):
            _, sp, said = line
            key = f"{voices.get(sp)}|{said}"
            if key in cache:
                return cache[key]
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "l.aiff"
                subprocess.run(["say", "-r", "150", "-o", str(f)] + (["-v", voices[sp]] if voices.get(sp) else []) + [said],
                               check=True, timeout=30, capture_output=True)
                secs = round(sfx_import.duration(f), 2)
            cache[key] = secs
            return secs
        with ThreadPoolExecutor(4) as ex:
            secs = list(ex.map(measure, lines))
        with TTS_LOCK:
            old = read_json(TTS_CACHE, {})
            old.update(cache)
            TTS_CACHE.write_text(json.dumps(old, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        gate_log(f"speech timing failed, using the estimate: {str(e)[:120]}")
        return None
    out = {}
    for (n, _, _), t in zip(lines, secs):
        out[n] = out.get(n, 0) + t + 0.1  # 0.1 s between two lines, like the preview
    return out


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


REPAIR_ROUNDS = 3
FATAL = ("length", "safe", "hard_limits", "scene_count", "no_map")  # broken by the tournament winner: skip repairs, fresh attempt
ATTEMPTS = 3  # 1 + 2 fresh attempts when the gate stays red
FAIL_WRITE = "Couldn't make a good script from this idea — try another one."
FAIL_CHANGE = "Couldn't apply that change cleanly."
SCANS = DATA / "scans"     # per script: the last quality scan (rounds, rows, summary)
FAILED = DATA / "failed"   # drafts that stayed red after every repair round (never in Saved scripts)


def tidy(text):
    """Deterministic fixes before a scan: no map name, known sound ids only, the stated length = the last scene's end."""
    text = script_check.strip_map(text)
    usable = [x for x in sounds() if not script_check.flagged(x)]
    ok = {x["id"] for x in usable}
    for bad in sorted(set(script_check.SFX_ID.findall(text)) - ok):  # unknown or flagged ids: the closest usable sound, everywhere
        m = closest_sound(bad, usable)
        if m:
            text = re.sub(rf"\b{re.escape(bad)}\b", m["id"], text)
    text, _ = validate_cues(text)
    sc = [s for s in script_check.scenes(text) if s["end"] is not None]
    if sc:
        text = re.sub(r"^(\s*(?:Maximum )?[Vv]ideo length:\s*)[\d.]+", lambda m: m.group(1) + f"{sc[-1]['end']:g}", text, count=1, flags=re.M)
    return text


def bible():
    return {c["name"].lower(): c for c in cast_members()}


def script_mode(sid=None, idea=None, mode=None):
    """sus or pov: the mode it was written in (META), else the idea's batch mode, else pov (old scripts)."""
    if mode in ("sus", "pov"):
        return mode
    if sid:  # a saved script: written before modes were stored = pov rules (its sus-only checks show n/a)
        return read_json(META, {}).get(sid, {}).get("mode") or "pov"
    return ((idea or {}).get("format") if (idea or {}).get("format") in ("sus", "pov") else None) or (idea or {}).get("mode") or "pov"


def check_ctx(sid=None, idea=None, loop=False, mode=None):
    """What the checks need: the library, the cast bible, the idea + its format, the loop flag, the mode and the last 10 other
    scripts. In sus mode the format's beats are its mandatory sus beats."""
    mode = script_mode(sid, idea, mode)
    fmt_entry = next((f for f in brainstorm.catalog()["formats"] if idea and f["id"] == idea.get("fmt")), None)
    if fmt_entry and mode == "sus" and fmt_entry.get("sus_beats"):
        fmt_entry = dict(fmt_entry, beats=[dict(b, **SUS_BEAT_OVERRIDES.get(b["id"], {})) for b in fmt_entry["sus_beats"]])
    others = [(f.stem, f.read_text()) for f in sorted(SCRIPTS.glob("*.md"), reverse=True) if f.stem != sid][:10]
    if mode == "sus":  # the style examples count as earlier scripts for the structural-copy check
        others += [(f"style example {n.split(':')[0]}", t) for n, t in sus_examples()]
    return {"library": sounds(), "bible": bible(), "idea": idea, "fmt": fmt_entry, "loop": loop, "mode": mode, "others": others,
            "catchphrases": catchphrases(), "sid": sid, "variety_recent": recent_features(sid)}


SUS_BEAT_OVERRIDES = {  # the catalog's sus beats, loosened so every script doesn't follow one template
    "reaction": {"say": "about 1 s: Noncha reacts. Any framing that differs from the last scripts (slow push-in, whip pan, his POV, "
                        "a wide hold, a dutch angle, a snap zoom); a sting is optional"},
    "acts": {"optional": True, "say": "Noncha acts (flees, plays hero, hides, calls for help on a toy phone), or skip it "
                                      "and use a second escalation"}}


def recent_features(sid=None, n=10):
    """Variety features of the last n saved scripts (newest first, the script itself left out). Code only, no model."""
    files = sorted(list(SCRIPTS.glob("*.md")) + list((DATA / "archive").glob("*.md")), key=lambda f: f.stem, reverse=True)
    out = []
    for f in files:
        if f.stem == sid:
            continue
        if sid and f.stem > sid:  # checking an older script: compare with the ones before it
            continue
        out.append(script_check.variety_features(f.read_text()))
        if len(out) == n:
            break
    return out


def judge(text, ctx):
    """The model checks, at the same time: simple ones on the fast model, the rest on the strong model, and the first-half guess
    followed by the not-guessable check. {check id: (status, detail)} plus premise/payoff/guess."""
    idea = ctx.get("idea")
    if idea:
        block = ("\nTHE IDEA this script was written from:\n" + "\n".join(f"- {k}: {idea[k]}" for k in ("title", "premise", "punchline") if idea.get(k))
                 + (f"\n- format: {ctx['fmt']['name']}: {ctx['fmt']['structure']}" if ctx.get("fmt") else ""))
        q = ("the premise AND the innocent reveal of THE IDEA are both clearly in the script; the reveal beat shows that truth (wording may differ)."
             if ctx.get("mode") == "sus" else
             "the premise AND the punchline of THE IDEA are both clearly in the script, and the last shot delivers that punchline (wording may differ).")
    else:
        block, q = "", "there is no idea to compare with: answer {\"ok\": true, \"detail\": \"no idea\"}."
    sus = ctx.get("mode") == "sus"
    keys = [k for k in script_check.MODEL_CHECKS if sus or k not in script_check.SUS_ONLY]
    resus_txt = (" SUS MODE: the one line after the reveal is the re-sus ending (it makes it suspicious again); that is required and"
                 " is not an explanation." if sus else "")
    ans, info = {}, {"guess": None}

    def ask(group, model=None, guess="", extra_out=False):
        """One judge call for a group of checks; a group that does not answer fails its own checks only."""
        if not group:
            return
        qs = "\n".join(f"{n}. " + JUDGE_QUESTIONS[k].format(follows_q=q, guess=guess.replace("{", "(").replace("}", ")"),
                                                            resus_ok=resus_txt) for n, k in enumerate(group, 1))
        try:
            out = claude(JUDGE_PROMPT.format(idea_block=block, script=text, questions=qs,
                                             keys=", ".join(f'"{k}"' for k in group) + (', "premise", "payoff"' if extra_out else ""),
                                             payoff_shot="reveal" if sus else "last shot")
                         .replace('Also write "premise"', 'Also write "premise"' if extra_out else 'Skip "premise"'), model=model)
            i, j = out.find("{"), out.rfind("}")
            got = json.loads(out[i:j + 1], strict=False)
        except Exception as e:  # noqa: BLE001
            got = {k: {"ok": False, "detail": f"the model check did not answer ({str(e)[:80]})"} for k in group}
        ans.update(got)

    def guess_chain():  # the not-guessable check needs the guess first (strong model for both)
        if "early_guess" not in keys:
            return
        half = script_check.first_half(text)
        g = _try(lambda: claude(GUESS_PROMPT.format(half=half), model=STRONG_MODEL or None).strip().splitlines()[0][:300]) if half else None
        info["guess"] = g or "(no guess: the first half was empty)"
        ask(["early_guess"], STRONG_MODEL or None, info["guess"])

    fast = [k for k in keys if k in FAST_CHECKS]
    strong = [k for k in keys if k not in FAST_CHECKS and k not in ("early_guess", "resus")]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:  # independent checks run at the same time
        futs = [ex.submit(ask, fast, FAST_MODEL), ex.submit(ask, strong, STRONG_MODEL or None, "", True), ex.submit(guess_chain)]
        if "resus" in keys:  # side by side with the hook, without the reveal
            futs.append(ex.submit(lambda: ans.update(resus=resus_compare(text))))
        for f in futs:
            f.result()
    res = {}
    for k in keys:
        a = ans.get(k) if isinstance(ans.get(k), dict) else {}
        ok = a.get("ok") is True or str(a.get("ok")).lower() == "true"
        res[k] = ("pass", str(a.get("detail") or "")[:200]) if ok else ("fail", str(a.get("detail") or "the model says no")[:300])
    if not idea:
        res["follows_idea"] = ("n/a", "no idea chosen")
    return res, {"premise": str(ans.get("premise", ""))[:300], "payoff": str(ans.get("payoff", ""))[:80], "guess": info["guess"]}


RESUS_PROMPT = """Two moments from a short video, shown side by side WITHOUT anything in between (you don't know the story).
A, the opening:
{hook}
B, the last 1-2 seconds:
{resus}
Judge them out of context, like a viewer who only sees these two moments:
1. Is B at least as alarming / dark as A? (B must sound or look at least as bad: a darker line, a bigger threat, someone else next.
   A cute or mild line like "your turn next weekend" is NOT darker than a line about someone being gone.)
2. Is B's alarming thing VISIBLY shown on screen (the Character/Camera lines show it), not only said?
ok = true only when BOTH are yes. Return ONLY JSON: {{"ok": true or false, "detail": "quote A's and B's lines, then say why in one sentence"}}"""


def resus_compare(text):
    """The re-sus check, strict: hook and re-sus side by side, without the reveal (knowing the innocent truth made the judge soft)."""
    sc = script_check.scenes(text)
    if len(sc) < 2:
        return {"ok": False, "detail": "no re-sus scene"}
    beat = lambda x: (script_check.BEAT.search(x["body"]) or [None, ""])[1].lower()
    last = next((x for x in reversed(sc) if "resus" in beat(x) or "re-sus" in beat(x)), sc[-1])
    show = lambda x: "\n".join(l.strip() for l in x["body"].splitlines()
                                if re.match(r"\s*(?:Camera|Character|Dialogue)", l) and "(none)" not in l)
    try:
        out = claude(RESUS_PROMPT.format(hook=show(sc[0]), resus=show(last)), model=STRONG_MODEL or None)
        i, j = out.find("{"), out.rfind("}")
        return json.loads(out[i:j + 1], strict=False)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"the re-sus check did not answer ({str(e)[:80]})"}


def repair_context(ctx):
    rows = ["SOUND ids you may use (id [tags] length):", sound_list_for_prompt(), "", "CAST BIBLE (look · voice):"]
    rows += [f"- {c['name']}: {c.get('look', '')} · voice: {c.get('voice', '')}" for c in cast_members()]
    if ctx.get("fmt") and ctx["fmt"].get("beats"):
        rows += ["", beat_outline(ctx["fmt"])]
    if ctx.get("idea"):
        rows += ["", idea_brief(ctx["idea"]).strip()]
    rows += ["", LOOP_RULE]
    return "\n".join(rows)


def beat_outline(f):
    """The format's beats for the writer: one ' Beat: <id>' line per scene, in this order."""
    if not f or not f.get("beats"):
        return ""
    return (f"STRUCTURE ({f['name']}): follow these beats in this order. Write one \" Beat: <beat id>\" line in every scene, right under Time.\n"
            "A beat may take more than one scene. Scene names are your own (do not use the beat ids as names).\n"
            + "\n".join(f"- {b['id']}{' (optional: may be left out)' if b.get('optional') else ''}: {b['say']}" for b in f["beats"]))


def gated(draft, ctx, label="Writing"):
    """The quality gate. draft() -> raw model text. ALL checks, then up to REPAIR_ROUNDS repairs; every repair gets every check
    (failed AND passing) and is checked in full again. A repair that makes it worse is thrown away (the next round repairs the
    best version so far). Returns (text or None, extras, scan record). The text is None when it is still red after the last round."""
    names = {c[0]: c[2] for c in script_check.CHECKS}
    rec = {"rounds": [], "loop": bool(ctx.get("loop")), "idea_id": (ctx.get("idea") or {}).get("id"), "at": time.time()}

    def publish(rows, rnd, phase):
        job_update(scan={"round": rnd, "rounds": REPAIR_ROUNDS, "phase": phase, "rows": rows, "summary": script_check.summary(rows)})

    publish([], 0, label.lower())
    text, extras = split_extras(draft())
    best = None  # (fails, text, rows, info)
    for rnd in range(REPAIR_ROUNDS + 1):
        cancelled()
        text = tidy(text)
        publish([], rnd, "checking")
        ctx["speech"] = speech_seconds(text)  # real line lengths for "dialogue fits its scene"
        fitted = script_check.fit_timing(text, ctx["speech"])  # lines too long for their scene: stretch in code, no model round
        if fitted:
            text = fitted
        if rnd == 0:  # fail fast: a winner that breaks a hard limit is not worth repairing; a fresh attempt is faster
            pre = script_check.code_checks(text, ctx)
            fatal = [k for k in FATAL if pre.get(k, ("pass",))[0] == "fail"]
            if fatal:
                rec["rounds"].append({"round": 0, "fatal": fatal, "rows": [], "summary": {}})
                rec.update(rows=[{"id": k, "status": "fail", "detail": pre[k][1]} for k in fatal], summary={}, info={},
                           hash=text_hash(text))
                gate_log(f"fail fast ({', '.join(fatal)}): " + "; ".join(pre[k][1][:100] for k in fatal))
                return None, extras, dict(rec, draft=text)
        verdict, info = judge(text, ctx)
        rows = script_check.scan(text, ctx, verdict)
        rec["rounds"].append({"round": rnd, "rows": rows, "summary": script_check.summary(rows)})
        bad = [r for r in rows if r["status"] == "fail"]
        if best is None or len(bad) < best[0]:
            best = (len(bad), text, rows, info)
        if not bad:
            publish(rows, rnd, "passed")
            rec.update(rows=rows, summary=script_check.summary(rows), info=info, hash=text_hash(text))
            return text, extras, rec
        if rnd == REPAIR_ROUNDS:
            break
        cancelled()
        n, base, brows, _ = best  # repair the best version so far, never a worse one
        publish(brows, rnd + 1, "repairing")
        fails = "\n".join(f"- {names[r['id']]}: {r['detail']}" for r in brows if r["status"] == "fail")
        passing = "\n".join(f"- {names[r['id']]}" for r in brows if r["status"] == "pass")
        text = claude(REPAIR_PROMPT.format(script=base, failures=fails, passing=passing, round=rnd + 1, rounds=REPAIR_ROUNDS,
                                           map_rule=script_check.MAP_RULE, writing=writing_rules(ctx), context=repair_context(ctx)))
        text = split_extras(text)[0]
    _, text, rows, info = best
    publish(rows, REPAIR_ROUNDS, "failed")
    rec.update(rows=rows, summary=script_check.summary(rows), info=info, hash=text_hash(text))
    return None, extras, dict(rec, draft=text)


def text_hash(text):
    import hashlib
    return hashlib.sha1(text.rstrip().encode()).hexdigest()[:12]


def save_scan(sid, rec):
    SCANS.mkdir(exist_ok=True)
    rec["rules_version"] = script_check.RULES_VERSION
    (SCANS / f"{sid}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1))


def load_scan(sid):
    return read_json(SCANS / f"{sid}.json", None)


def scan_script(sid, text=None, full=False):
    """The scan of a saved script. Without full: the code checks now + the model rows of the last full scan (stale
    after a manual edit). With full: the model checks run again too. Saved in data/scans/<sid>.json."""
    text = text if text is not None else (SCRIPTS / f"{sid}.md").read_text()
    meta = read_json(META, {}).get(sid, {})
    old = load_scan(sid) or {}
    ctx = check_ctx(sid, find_idea(meta.get("idea_id")), bool(meta.get("loop", old.get("loop"))), meta.get("mode"))
    ctx["speech"] = speech_seconds(text)
    h = text_hash(text)
    if full:
        verdict, info = judge(text, ctx)
        rows = script_check.scan(text, ctx, verdict)
        rec = dict(old, rows=rows, summary=script_check.summary(rows), info=info, hash=h, model_hash=h, edited=False, at=time.time())
    else:
        prev = {r["id"]: r for r in old.get("rows", [])}
        fresh = old.get("model_hash", old.get("hash")) == h
        verdict = {}
        for k in script_check.MODEL_CHECKS:
            r = prev.get(k)
            if r and r["status"] in ("pass", "fail", "n/a"):
                verdict[k] = (r["status"], r["detail"] if fresh or r["detail"].startswith("(before") else f"(before your edit) {r['detail']}")
        rows = script_check.scan(text, ctx, verdict or None)
        rec = dict(old, rows=rows, summary=script_check.summary(rows), hash=h, edited=bool(old) and not fresh, at=time.time())
        rec.setdefault("model_hash", old.get("hash"))
    save_scan(sid, rec)
    return rec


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


def catchphrases():
    return [c["catchphrase"] for c in cast_members() if c.get("catchphrase")]


def catchphrase_rule(sid=None):
    """Catchphrases are optional: max once in a script, and in at most 1 of every 3 scripts (not when one of the last 2 had one)."""
    phrases = [c["catchphrase"] for c in cast_members() if c.get("catchphrase")]
    last = [(f.stem, f.read_text()) for f in sorted(SCRIPTS.glob("*.md"), reverse=True) if f.stem != sid][:2]
    used = [i for i, t in last if script_check.catchphrase_uses(t, phrases)]
    if not phrases:
        return "CATCHPHRASES: none."
    if used:
        return (f"CATCHPHRASES: NOT allowed in this script (one of the last 2 scripts already used one). Do not write "
                + ", ".join(phrases) + ".")
    return ("CATCHPHRASES: optional, at most ONCE in the whole script and only when it really lands. Most scripts have none. "
            "The cast's catchphrases: " + ", ".join(phrases) + ".")


def writing_rules(ctx=None, sid=None):
    v = variety_text(sid or (ctx or {}).get("sid")) if (ctx or {}).get("mode", "sus") == "sus" else ""
    return WRITING_RULES.format(catchphrase=catchphrase_rule(sid)) + ("\n" + v if v else "")


def cast_for_script():
    rows = [f" {c['name']}: {c.get('look', '')} · voice: {c.get('voice', '')}" +
            (f"   (personality: {c['personality']})" if c.get("personality") else "") for c in cast_members()]
    return ("RECURRING CAST: when one of these characters is in the video, copy their look and voice EXACTLY into the Cast block "
            "(the part in brackets is only for you, do not copy it). Only invent a new character when the idea needs one, and mark it "
            "with \"(new)\" after the name in the Cast block, e.g. \" Lunch Lady (new): ...\". Dialogue lines use the name without \"(new)\".\n"
            + "\n".join(rows))


IDEA_SHOW = 6  # ideas.json holds only the cards on screen; older ideas live in the history for the no-repeat check
REACTIONS = DATA / "reactions.json"  # the user's 👍/👎 on scripts and reasons for dismissed ideas (newest last)
DISMISS_REASONS = ["not sus enough", "boring", "seen it", "unsafe", "doesn't make sense", "other"]


def react(entry):
    with ILOCK:
        items = read_json(REACTIONS, [])
        if entry.get("sid"):  # one vote per script: the newest counts
            items = [x for x in items if x.get("sid") != entry["sid"]]
        items.append(dict(entry, at=time.time()))
        REACTIONS.write_text(json.dumps(items[-500:], ensure_ascii=False, indent=1))


def taste_text(n=30):
    """The last n reactions as 'what the user likes / hates' for the brainstorm and the critic."""
    items = read_json(REACTIONS, [])[-n:]
    likes = [f"- {x['title']}" for x in items if x.get("vote") == "up"]
    hates = [f"- {x['title']}" + (f" (why: {x['reason']})" if x.get("reason") else "") for x in items if x.get("vote") == "down" or x.get("reason")]
    if not likes and not hates:
        return ""
    return ("THE USER'S TASTE (their latest reactions; do more of what they like, nothing like what they hate):\n"
            + ("LIKES:\n" + "\n".join(likes) + "\n" if likes else "") + ("HATES:\n" + "\n".join(hates) if hates else ""))


def idea_mode(i):
    return i.get("format") if i.get("format") in ("sus", "pov") else "pov"


def idea_list(items):
    """The ideas the page shows: the first IDEA_SHOW in stored order (a new batch is saved first, a refreshed idea keeps its place)."""
    return items[:IDEA_SHOW]


def prune_ideas(items):
    """Ideas beyond the first IDEA_SHOW leave ideas.json (they stay in the history for the no-repeat check)."""
    gone = items[IDEA_SHOW:]
    if gone:
        brainstorm.remember(gone)
    return items[:IDEA_SHOW]


def idea_used(idea_id):
    """An idea that became a script leaves the idea list (it stays in the history for the no-repeat check)."""
    if not idea_id:
        return
    with ILOCK:
        items = ideas()
        left = [i for i in items if i["id"] != idea_id]
        if len(left) != len(items):
            brainstorm.remember([i for i in items if i["id"] == idea_id])
            save_ideas(left)


def find_idea(idea_id):
    if not idea_id:
        return None
    it = next((i for i in ideas() if i["id"] == idea_id), None)
    if not it:  # dismissed or cleared since: the history still has the key fields
        it = next((dict(h, fmt=h.get("format")) for h in brainstorm.history() if h.get("id") == idea_id), None)
    return it


def idea_brief(it, mode="pov"):
    """The full brainstorm idea for the script prompt. The punchline is a hard requirement (in sus mode: the reveal)."""
    if not it:
        return ""
    cat = brainstorm.catalog()
    f = next((x for x in cat["formats"] if x["id"] == it.get("fmt")), None)
    trend = next((t for t in visible_trends() if t["name"] == it.get("trend")), None) if it.get("trend") else None
    rows = [f"Title: {it.get('title', '')}"]
    if f:
        rows.append(f"Comedy format: {f['name']}: {f['structure']}")
    punch = ("Innocent reveal (the reveal beat must show exactly this; the re-sus ending comes after it)" if mode == "sus" else
             "Punchline (the LAST shot must deliver exactly this; do not swap it for another joke)")
    for key, label in (("premise", "Premise"), ("sus_line", "HOOK, the sus line (the first line of the video, word for word)"),
                       ("sus_who", "Who says/writes the sus line"), ("sus_where", "Where Noncha hears or sees it"),
                       ("sus_beat", "The sus/creepy moment"), ("escalation", "Escalation (each worse than the last)"), ("punchline", punch),
                       ("resus", "Re-sus ending (the last 1-2 s)"),
                       ("noncha", "Noncha's role"), ("setting", "Setting"), ("other", "Main other character"), ("cast", "Cast")):
        if it.get(key):
            rows.append(f"{label}: {it[key] if isinstance(it[key], str) else ', '.join(it[key])}")
    if it.get("trend"):
        ty = brainstorm.trend_type(trend) if trend else "trend"
        rows.append(f"Trend: {it['trend']} ({ty}). " + {"game": "It is the SETTING or the game Noncha is playing, never a speaker.",
                                                         "event": "It is the timing or context.",
                                                         }.get(ty, "Something a character says or does once, naturally."))
    return ("THE IDEA FROM THE BRAINSTORM (keep this premise; " + ("reveal exactly this innocent truth, then the re-sus ending" if mode == "sus" else "end on this punchline") + "):\n") + "\n".join("- " + r for r in rows) + "\n\n"


EXTRAS = DATA / "extras"  # per script: alternative hooks and titles
VARIANTS = DATA / "variants"  # per script: the 2 runners-up of the tournament ("other versions")
N_VARIANTS = 3
VARIANT_STEER = [
    "VERSION 1 of 3: the strongest, most direct version of the idea.",
    "VERSION 2 of 3: use a DIFFERENT opening line and a different escalation than the obvious one (same idea, same reveal).",
    "VERSION 3 of 3: a different way Noncha reacts and acts, and a different last line than the obvious one (same idea, same reveal).",
]
TOURNAMENT_PROMPT = """You are the head writer of "Noncha", a YouTube Shorts channel: Roblox-style 3D POV comedy for kids and teens (8-15).
Below are {n} versions of the same {kind} video. Rank them head to head: which one would actually go viral?
Judge, in this order of weight:
{criteria}
Shorter wins when two are otherwise equal. A version over 22 seconds loses to any version that is not.
{scans}
{versions}
Return ONLY this JSON:
{{"ranking": [version numbers, best first], "reason": "one or two sentences: why the winner beats the other two (be specific)",
 "notes": {{"1": "one short sentence on its biggest strength or weakness", "2": "...", "3": "..."}}}}"""
CRITERIA = {
    "sus": ["how SUS the hook (first line) is on its own, out of context",
            "the viewer believes the dark version until the reveal (nothing gives it away early)",
            "the reveal is clear in ONE shot, without anyone explaining it",
            "how strong the re-sus ending is (it makes it suspicious all over again)",
            "the \"WAIT WHAT 💀\" factor: would a 13-year-old send it to a friend?",
            "variety: a version that repeats the recent scripts' reaction shot, reveal sound, re-sus sound or structure (see VARIETY "
            "below) loses to one that doesn't",
            "length: 10-18 s is ideal"],
    "pov": ["how strong the hook (first line) is",
            "the joke is not guessable before the last 30% of the video",
            "the punchline is clear in ONE shot, nothing explained after it",
            "no random lines: every line pushes the joke",
            "the \"WAIT WHAT 💀\" factor: would a 13-year-old send it to a friend?",
            "length: 10-18 s is ideal"],
}


def tournament(drafts, ctx):
    """drafts: [(text, extras)]. One critic call ranks them head to head. Returns (order of indexes best first, reason, notes)."""
    mode = ctx.get("mode", "pov")
    scans = []
    for k, (t, _) in enumerate(drafts, 1):
        rows = script_check.scan(t, ctx)
        bad = [f"{r['name']}: {r['detail']}" for r in rows if r["status"] == "fail"]
        scans.append(f"Version {k}: {len(bad)} rule problems" + (": " + "; ".join(bad)[:300] if bad else ""))
    versions = "\n".join(f"=== VERSION {k} ===\n{t}\n" for k, (t, _) in enumerate(drafts, 1))
    try:
        out = claude(TOURNAMENT_PROMPT.format(n=len(drafts), kind=mode, criteria="\n".join(f"{i}. {c}" for i, c in enumerate(CRITERIA[mode], 1)),
                                              scans="Automatic rule checks (problems can still be repaired, but count them):\n" + "\n".join(scans) + "\n"
                                              + ((variety_text(ctx.get("sid")) + "\n") if mode == "sus" else ""),
                                              versions=versions))
        i, j = out.find("{"), out.rfind("}")
        ans = json.loads(out[i:j + 1], strict=False)
        order = [int(x) - 1 for x in ans.get("ranking", []) if str(x).strip().isdigit() and 0 < int(x) <= len(drafts)]
        order = list(dict.fromkeys(order)) + [k for k in range(len(drafts)) if k not in order]
        notes = ans.get("notes") if isinstance(ans.get("notes"), dict) else {}
        return order, str(ans.get("reason", ""))[:500], [str(notes.get(str(k + 1), ""))[:200] for k in range(len(drafts))]
    except Exception as e:  # noqa: BLE001
        return list(range(len(drafts))), f"(the ranking call failed: {str(e)[:100]}; version 1 was used)", [""] * len(drafts)


SUS_EXAMPLES = APP / "sus_examples.md"  # editable reference scripts for sus mode (2 per call, rotating)


def sus_examples():
    """[(name, text)] from sus_examples.md; lines starting with # are notes and are left out."""
    if not SUS_EXAMPLES.exists():
        return []
    out = []
    for line in SUS_EXAMPLES.read_text().splitlines():
        m = re.match(r"===\s*EXAMPLE\s*([^=]*?)\s*===", line)
        if m:
            out.append([m.group(1), []])
        elif out and not line.startswith("#"):
            out[-1][1].append(line)
    return [(n, "\n".join(t).strip()) for n, t in out if "".join(t).strip()]


def style_block(k=0):
    """Sus mode: 2 reference scripts, a different pair for every call (rotates with the number of saved scripts and the version)."""
    ex = sus_examples()
    if len(ex) < 2:
        return ""
    base = len(list(SCRIPTS.glob("*.md"))) * N_VARIANTS + k
    pair = [ex[(2 * base) % len(ex)], ex[(2 * base + 1) % len(ex)]]
    return ("\nSTYLE REFERENCE: two example sus scripts (short form). Copy only the ENERGY and the rhythm: a short sus hook, a freeze,\n"
            "worse and worse, (sometimes) Noncha acts, a one-shot reveal nobody explains, a re-sus ending. NEVER copy their story, lines,\n"
            "reveal, scene names, camera moves or sounds: yours must be about the idea below, and its reaction shot, reveal sound and\n"
            "re-sus sound must differ from the recent scripts (see VARIETY).\n"
            + "\n".join(f"--- Example {n} ---\n{t}" for n, t in pair) + "\n--- end of examples ---\n")


def write_variants(prompt, ctx):
    """N_VARIANTS drafts in parallel, then the tournament. Returns (winner raw text, info, runners-up [{text, note}])."""
    from concurrent.futures import ThreadPoolExecutor
    job_update(scan={"round": 0, "rounds": REPAIR_ROUNDS, "phase": "variants", "rows": [], "summary": {}})
    with ThreadPoolExecutor(N_VARIANTS) as ex:  # prompt(k): the prompt for version k (its own pair of style examples)
        outs = list(ex.map(lambda k: _try(lambda: claude(prompt(k) + "\n\n" + VARIANT_STEER[k])), range(N_VARIANTS)))
    cancelled()
    drafts = [(tidy(split_extras(o)[0]), split_extras(o)[1]) for o in outs if o]
    if not drafts:
        raise RuntimeError("none of the 3 versions could be written")
    job_update(scan={"round": 0, "rounds": REPAIR_ROUNDS, "phase": "ranking", "rows": [], "summary": {}})
    order, reason, notes = tournament(drafts, ctx) if len(drafts) > 1 else ([0], "only one version could be written", [""])
    win = drafts[order[0]]
    info = {"reason": reason, "ranking": [k + 1 for k in order], "notes": notes, "versions": len(drafts)}
    rest = [{"rank": r + 2, "version": k + 1, "text": drafts[k][0], "note": notes[k]} for r, k in enumerate(order[1:])]
    raw = win[0] + ("\n===EXTRAS===\n" + json.dumps(win[1], ensure_ascii=False) if win[1] else "")
    return raw, info, rest


def _try(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


def load_variants(sid):
    return read_json(VARIANTS / f"{sid}.json", {"variants": []})


def save_variants(sid, v):
    VARIANTS.mkdir(exist_ok=True)
    (VARIANTS / f"{sid}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))


def use_variant(sid, k):
    """Puts runner-up k through the scan gate. Green: it becomes the script and the current version becomes a runner-up.
    Red: nothing changes."""
    v = load_variants(sid)
    if not 0 <= k < len(v.get("variants", [])):
        raise ValueError("no such version")
    meta = read_json(META, {}).get(sid, {})
    ctx = check_ctx(sid, find_idea(meta.get("idea_id")), bool(meta.get("loop")), meta.get("mode"))
    text, _, rec = gated(lambda: v["variants"][k]["text"], ctx, "Checking")
    if text is None:
        gate_log(f"use version {k} of {sid} red")
        return {"saved": False, "sid": sid, "message": "Couldn't use that version cleanly; the current one stays."}
    old = (SCRIPTS / f"{sid}.md").read_text()
    picked = v["variants"][k]
    v["variants"][k] = {"rank": picked.get("rank"), "version": "previous", "text": old, "note": "the version that was used before"}
    save_variants(sid, v)
    save(sid, text)
    rec["model_hash"] = rec["hash"]
    rec["tournament"] = (load_scan(sid) or {}).get("tournament")
    save_scan(sid, rec)
    ensure_extras(sid)
    return {"saved": True, "sid": sid}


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
    bad = script_check.banned_words(t)  # alternative titles: no pain/abuse or hard-limit words either
    return [w for w in script_check.check(tmp, [])[0] if w.startswith("Title")] + ([f"Title: {bad}"] if bad else [])


EXTRAS_KEYS = ("pinned_comment", "hooks", "titles")
EXTRAS_PROMPT = """Here is a finished script for the Noncha channel (Roblox-style 3D POV shorts for kids and teens):
---
{script}
---
{map_rule}
Write ONLY the extras for this exact script (do not change or repeat the script). The titles follow the title rule: "POV:", a sus
title quotes the suspicious line WITHOUT the answer, one emoji, then #roblox #robloxanimation, max 100 characters. Dark is fine;
pain, abuse and hard-limit words are not. Cast members keep their cast-sheet role (Mom is never "the manager").
{extras}"""


def extras_complete(ex):
    return all(ex.get(k) for k in EXTRAS_KEYS)


def clean_extras(ex):
    """Only well-formed extras without pain/abuse or hard-limit words."""
    bw, out = script_check.banned_words, {}
    pc = ex.get("pinned_comment")
    if isinstance(pc, str) and pc.strip() and not bw(pc):
        out["pinned_comment"] = pc.strip()
    hooks = [h for h in ex.get("hooks") or [] if isinstance(h, dict) and str(h.get("line") or "").strip() and not bw(str(h["line"]))]
    titles = [t for t in ex.get("titles") or [] if isinstance(t, dict) and str(t.get("title") or "").strip() and not bw(str(t["title"]))]
    if hooks:
        out["hooks"] = hooks[:3]
    if titles:
        out["titles"] = titles[:3]
    return out


def make_extras(sid):
    """Pinned comment, 3 openings and 3 titles for a saved script that has none (one model call). Only fills what is missing:
    extras that are already there are never replaced."""
    path = EXTRAS / f"{sid}.json"
    old = read_json(path, {})
    if extras_complete(old):
        return {"extras": "complete", "sid": sid}
    out = claude(EXTRAS_PROMPT.format(script=(SCRIPTS / f"{sid}.md").read_text(), map_rule=script_check.MAP_RULE,
                                      extras=EXTRAS_RULES.replace("AFTER the script, write", "Write")), model=BRAINSTORM_MODEL)
    new = clean_extras(split_extras(out if "===EXTRAS===" in out else "===EXTRAS===\n" + out)[1])
    merged = dict(old, **{k: new[k] for k in EXTRAS_KEYS if not old.get(k) and new.get(k)})
    if merged == old:
        raise RuntimeError("the model returned no usable extras; try again")
    EXTRAS.mkdir(exist_ok=True)
    write_atomic(path, json.dumps(merged, ensure_ascii=False, indent=1))
    return {"extras": "made", "sid": sid}


def ensure_extras(sid):
    """After a script is saved: extras for every saved script (a failed call is logged, the script stays saved)."""
    if extras_complete(read_json(EXTRAS / f"{sid}.json", {})):
        return
    try:
        make_extras(sid)
    except Exception as e:  # noqa: BLE001
        gate_log(f"extras for {sid} failed: {str(e)[:120]}")


def load_extras(sid):
    ex = read_json(EXTRAS / f"{sid}.json", {})
    bw = script_check.banned_words  # alternatives with pain/abuse or hard-limit words are never offered
    ex["titles"] = [t for t in ex.get("titles", []) if not bw(t.get("title", ""))]
    ex["hooks"] = [h for h in ex.get("hooks", []) if not bw(h.get("line", ""))]
    if ex.get("pinned_comment") and bw(ex["pinned_comment"]):
        ex.pop("pinned_comment")
    for t in ex.get("titles", []):
        t["problems"] = title_problems(t.get("title", ""))
    f = SCRIPTS / f"{sid}.md"
    if f.exists():  # a title that calls a cast member by a job they don't have (Mom = "the manager")
        text = f.read_text()
        for t in ex.get("titles", []):
            t["problems"] += [f"Title: {x.split(':')[0]}" for x in script_check.role_problems(text, only=t.get("title", ""))]
    ex["missing"] = [k for k in EXTRAS_KEYS if not ex.get(k)]
    return ex


def generate(idea, trend, format_name="sus", idea_id=None, loop=False, direction=""):
    it = find_idea(idea_id)
    ctx = check_ctx(None, it, loop, format_name if format_name in ("sus", "pov") else None)
    brief = idea_brief(it, ctx["mode"])

    def prompt(k=0):
        return (SCRIPT_PROMPT.format(rules=rules(), style=style_block(k) if ctx["mode"] == "sus" else "", map_rule=script_check.MAP_RULE, cast=cast_for_script(), writing=writing_rules(ctx),
                                           example=(APP / fmt(ctx["mode"])["example"]).read_text(), format_rules=fmt(ctx["mode"])["rules"], layout=LAYOUT,
                                           beats=beat_outline(ctx.get("fmt")),
                                           sound=SOUND_RULES.format(library=sound_list_for_prompt()),
                                           idea=brief + (("Notes from the user:\n" if brief else "") + idea.strip() if idea.strip() else
                                                         ("" if brief else "(pick something funny around the trend)")),
                                           trend=(f"Trend to use: {trend}\n" if trend else "")
                                           + (f"Direction from the user (where they want to go; follow it unless the idea says otherwise): {direction.strip()}\n"
                                              if direction.strip() else ""),
                                           loop=LOOP_RULE, extras=EXTRAS_RULES))
    t0 = time.time()
    for attempt in range(1, ATTEMPTS + 1):  # a fresh attempt (3 new versions) when the gate stays red
        won = {}
        job_update(attempt=attempt, attempts=ATTEMPTS)

        def draft():  # 3 versions, the tournament winner goes through the gate
            raw, won["info"], won["rest"] = write_variants(prompt, ctx)
            return raw
        text, extras, rec = gated(draft, ctx, "Writing")
        rec["tournament"] = won.get("info")
        rec["attempt"], rec["seconds"] = attempt, round(time.time() - t0)
        if text is not None:
            break
        FAILED.mkdir(exist_ok=True)  # still red: nothing is saved as a script; the details go to the log only
        (FAILED / f"{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(
            dict(rec, request={"idea": idea, "trend": trend, "format": format_name, "idea_id": idea_id, "loop": loop},
                 runners_up=won.get("rest")), ensure_ascii=False, indent=1))
        gate_log(f"generate attempt {attempt}/{ATTEMPTS} red (idea {idea_id or '-'}): "
                 + "; ".join(f"{r['id']}: {r['detail'][:120]}" for r in rec["rows"] if r["status"] == "fail"))
    else:
        return {"saved": False, "message": FAIL_WRITE, "attempts": ATTEMPTS, "seconds": round(time.time() - t0)}
    sid = time.strftime("%Y%m%d-%H%M%S")
    save(sid, text)
    rec["model_hash"] = rec["hash"]
    save_scan(sid, rec)
    if won.get("rest"):
        save_variants(sid, {"reason": won["info"]["reason"], "variants": won["rest"]})
    if extras:
        EXTRAS.mkdir(exist_ok=True)
        (EXTRAS / f"{sid}.json").write_text(json.dumps(clean_extras(extras) or extras, ensure_ascii=False, indent=1))
    meta = read_json(META, {})
    meta[sid] = {"idea_id": idea_id, "loop": bool(re.search(r"^\s*Loop:\s*yes\b", text, re.M | re.I)), "mode": ctx["mode"], "premise": rec.get("info", {}).get("premise", ""),
                 "payoff": rec.get("info", {}).get("payoff", "")}
    if not idea_id:
        meta[sid].pop("idea_id")
    write_atomic(META, json.dumps(meta, indent=1))
    idea_used(idea_id)  # the idea leaves the list once its script is saved
    ensure_extras(sid)  # last: the script, its meta and the idea list are already safe if this call fails or hangs
    return {"saved": True, "sid": sid, "attempts": rec["attempt"], "seconds": rec["seconds"]}


def change(sid, instruction):
    meta = read_json(META, {}).get(sid, {})
    ctx = check_ctx(sid, find_idea(meta.get("idea_id")), bool(meta.get("loop")), meta.get("mode"))

    def draft():
        return claude(CHANGE_PROMPT.format(script=(SCRIPTS / f"{sid}.md").read_text(), rules=rules(),
                                           sound=SOUND_RULES.format(library=sound_list_for_prompt()), change=instruction,
                                           layout=LAYOUT, map_rule=script_check.MAP_RULE, writing=writing_rules(ctx, sid)))
    text, _, rec = gated(draft, ctx, "Changing")
    if text is None:  # still red: the old version stays
        gate_log(f"change of {sid} red ({instruction[:80]}): "
                 + "; ".join(f"{r['id']}: {r['detail'][:120]}" for r in rec["rows"] if r["status"] == "fail"))
        return {"saved": False, "sid": sid, "message": FAIL_CHANGE}
    save(sid, text)
    rec["model_hash"] = rec["hash"]
    rec["tournament"] = (load_scan(sid) or {}).get("tournament")
    save_scan(sid, rec)
    ensure_extras(sid)
    return {"saved": True, "sid": sid}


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

    # The API has no login: any website the user visits could send requests to it. Browsers always send Origin on
    # cross-site POST/PUT/DELETE, so a foreign Origin is refused, and JSON bodies must say so (a "simple" text/plain or
    # form POST needs no CORS preflight, so it could otherwise start a paid job). No OPTIONS handler and no CORS headers
    # on purpose: a cross-site preflight fails, which blocks everything else.
    ALLOWED_ORIGINS = (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")

    def refuse_write(self, needs_json=True):
        """An error response was sent (True) when this write request must be refused."""
        if not self.ok_host():
            self.send(403, {"error": "wrong host"})
            return True
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self.ALLOWED_ORIGINS:
            self.send(403, {"error": "requests from other sites are not allowed"})
            return True
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if needs_json and ctype != "application/json":
            self.send(415, {"error": "send JSON (Content-Type: application/json)"})
            return True
        return False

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
        if p == "/api/ideas/job":  # a New ideas job that is still running (the page picks it up after a reload)
            return self.send(200, {"job": next((k for k, j in JOBS.items() if j.get("key") == "ideas" and j["state"] == "running"), None)})
        if p.split("?")[0] == "/api/ideas":
            with ILOCK:
                items = ideas()  # read only: a page load never rewrites ideas.json (New ideas does that)
            return self.send(200, idea_list(items))
        if p == "/api/rules":
            return self.send(200, rules(), "text/plain")
        if p == "/api/cast":
            return self.send(200, cast_text(), "text/plain")
        if p == "/api/scripts":
            fs = sorted(SCRIPTS.glob("*.md"), reverse=True)
            st = read_json(STATUS, {})
            votes = {x["sid"]: x.get("vote") for x in read_json(REACTIONS, []) if x.get("sid")}
            out = []
            for f in fs:
                t = f.read_text()
                out.append({"id": f.stem, "title": title_of(t), "status": st.get(f.stem, "written"), "vote": votes.get(f.stem)})
            return self.send(200, out)
        if p == "/api/sfx":
            ss = [dict(x, flagged=script_check.flagged(x)) for x in sounds()]
            return self.send(200, {"sounds": ss, "tags": sorted({t for x in ss for t in (x.get("tags") or []) if t})})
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
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/scan", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, scan_script(m.group(1)))
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/variants", p)
        if m:
            v = load_variants(m.group(1))
            v["tournament"] = (load_scan(m.group(1)) or {}).get("tournament")
            return self.send(200, v)
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/extras", p)
        if m:
            return self.send(200, load_extras(m.group(1)))
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/export", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            try:
                return self.send(200, script_check.export((SCRIPTS / f"{m.group(1)}.md").read_text()))
            except ValueError as e:
                return self.send(422, {"error": "The script can't be parsed cleanly", "problems": e.args[0]})
        if p == "/api/queue":
            with QLOCK:
                now = time.time()
                items = [dict(q, elapsed=round((q.get("finished") or now) - q["started"]) if q.get("started") else 0) for q in QUEUE[-20:]]
                return self.send(200, {"items": items, "busy": any(q["state"] not in ("done", "failed") for q in QUEUE)})
        if p.startswith("/api/jobs/"):
            return self.send(200, JOBS.get(p.rsplit("/", 1)[1], {"state": "error", "error": "unknown job"}))
        sid = self.sid()
        if sid:
            return self.send(200, (SCRIPTS / f"{sid}.md").read_text(), "text/plain")
        self.send(404, {})

    def do_POST(self):
        if self.refuse_write():
            return
        b, p = self.body(), self.path
        m = re.fullmatch(r"/api/jobs/([a-f0-9]+)/cancel", p)
        if m:  # the job stops at its next model call; nothing half-done is saved
            if JOBS.get(m.group(1), {}).get("state") == "running":
                JOBS[m.group(1)]["cancel"] = True
            return self.send(200, {"ok": True})
        if p == "/api/generate":
            return self.send(200, {"job": job(lambda: generate(b.get("idea", ""), b.get("trend", ""), "sus", b.get("idea_id"),
                                                                  bool(b.get("loop")), direction=b.get("direction", "")))})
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
            return self.send(200, {"job": job(lambda: make_ideas(b.get("extra", ""), "sus", b.get("like"),
                                                                 bool(b.get("surprise"))), "ideas")})
        if p == "/api/queue":  # "Write N scripts": the ticked ideas, each through the full gate
            got = [i for i in ideas() if i["id"] in set(b.get("ids") or [])]
            for it in got:
                enqueue(it, b.get("direction", ""))
            return self.send(200, {"queued": len(got)})
        if p == "/api/ideas/fill":  # the ↻ on an empty spot
            return self.send(200, {"job": job(lambda: replace_idea(None, b.get("extra", "")))})
        m = re.fullmatch(r"/api/ideas/([a-f0-9]+)/replace", p)
        if m:  # the ↻ on one card
            return self.send(200, {"job": job(lambda: replace_idea(m.group(1), b.get("extra", "")))})
        m = re.fullmatch(r"/api/ideas/([a-f0-9]+)/used", p)
        if m:
            idea_used(m.group(1))
            return self.send(200, {"ok": True})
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
            rec = scan_script(m.group(1), b.get("text") or None)
            return self.send(200, rec)
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/scan", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: scan_script(m.group(1), full=True))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/preview", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: preview_track(m.group(1)))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/render", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: render_track(m.group(1)))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/react", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            vote = b.get("vote") if b.get("vote") in ("up", "down") else None
            react({"kind": "script", "sid": m.group(1), "title": title_of((SCRIPTS / f"{m.group(1)}.md").read_text()),
                   "mode": read_json(META, {}).get(m.group(1), {}).get("mode", "pov"), "vote": vote})
            return self.send(200, {"ok": True, "vote": vote})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/variants/(\d+)/use", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            sid, k = m.group(1), int(m.group(2))
            return self.send(200, {"job": job(lambda: use_variant(sid, k))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/extras", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():  # "generate extras" for an older script (one model call)
            return self.send(200, {"job": job(lambda: make_extras(m.group(1)))})
        m = re.fullmatch(r"/api/scripts/(\d{8}-\d{6})/change", p)
        if m and (SCRIPTS / f"{m.group(1)}.md").exists():
            return self.send(200, {"job": job(lambda: change(m.group(1), b.get("change", "")))})
        self.send(404, {})

    def do_PUT(self):
        if self.refuse_write():
            return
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
        if self.refuse_write(needs_json=False):  # no body (Undo timers and the page-close keepalive send none)
            return
        m = re.fullmatch(r"/api/ideas/([a-f0-9]+)", self.path.split("?")[0])
        if m and self.ok_host():
            with ILOCK:
                items = ideas()
                gone = [i for i in items if i["id"] == m.group(1)]
                if not gone:
                    return self.send(404, {"error": "idea not found"})
                brainstorm.remember(gone, dismissed=True)  # dismissed = never suggest anything like this again
                save_ideas([i for i in items if i["id"] != m.group(1)])
            reason = re.search(r"[?&]reason=([^&]+)", self.path)
            if reason:
                from urllib.parse import unquote
                react({"kind": "idea", "id": m.group(1), "title": gone[0]["title"], "mode": idea_mode(gone[0]),
                       "reason": unquote(reason.group(1))[:80]})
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
    if sfx_import.SEED.exists() and not sfx_import.MANIFEST.exists():  # first start (fresh clone): build the SFX library
        if shutil.which("ffmpeg"):
            print("First start: fetching the SFX library in the background…")
            threading.Thread(target=lambda: print("SFX library: %d added, %d failed" % sfx_import.import_seed(MLOCK)),
                             daemon=True).start()
        else:
            print("No ffmpeg found: install it (brew install ffmpeg) and restart to get the SFX library.")
    for _ in range(QUEUE_WORKERS):
        threading.Thread(target=queue_worker, daemon=True).start()
    print(f"Noncha POV Script Factory on http://127.0.0.1:{PORT}")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()  # loopback only: never reachable from the network
