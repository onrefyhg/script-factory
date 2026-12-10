# Noncha POV Script Factory

One page, three parts:
- **Left: Ideas.** Brainstorm 8 POV ideas that mix this week's trends with relatable situations. Each idea is a title plus Noncha's role. Click one to put it in the idea box.
- **Middle: Write.** Trends of this week (click one to use it), your idea, then **Write script**. You get one script in the house format (`layout_template.md`, placeholders only, so no story gets copied): one title, one description, the setting and scenes with Time, Beat, Camera, FOV, Character, Dialogue, Tone and Sound. The scene structure comes from the idea's format (its `beats` in `idea_formats.json`). You can edit the script on the page (it saves itself), or ask for a change.
- **Right: Rules.** The rules every video must follow, such as the 30-second maximum. Edit them and click **Save rules**; **reset** goes back to `rules.default.md`.

Start: double-click `start.command` (or `python3 server.py`) → http://127.0.0.1:7790

### First time on a new Mac
1. Install Python 3, ffmpeg (`brew install ffmpeg`) and the `claude` CLI, and log in to `claude` once.
2. `git clone https://github.com/onrefyhg/script-factory.git`, then double-click `start.command`.
3. On the first start the server builds the SFX library by itself: the own sounds come with the repo
   (`sfx_library/own/`), the meme sounds are fetched again from their pages (`sfx_seed.json`, ~15 s).
   By hand: `python3 sfx_import.py --seed`.
4. `data/` starts empty: your own scripts, ideas and rules are made there.

Everything runs through the local `claude` CLI, so it is free on your subscription. The trends are found with Claude's web search: they refresh by themselves when they are older than 3 days, and the **↻ refresh** button forces it.

Data lives in `data/` (not in git): `scripts/*.md`, `trends.json`, `ideas.json`, `rules.md`.

## SFX library
- Tab **SFX library**: listen (▶), search, filter by tag, rename, edit tags, delete, add a sound (a link or `search: term`), and **search again** to try the next Myinstants result.
- Command line: `python3 sfx_import.py` reads `meme_links.txt`; `--force` processes everything again; `--studio` adds the copyright-free SFX that Noncha Studio synthesized.
- Every sound is trimmed (silence) and normalized to -14 LUFS, and stored in `sfx_library/` with `sfx_library.json` (not in git; rebuild it with the two commands above).
- Scripts get a `Time:` line per scene and a `🔊 Audio track` block (`{"t", "sfx", "vol", "note"}`) that only uses ids from the library. Unknown ids are replaced by the closest match or dropped, with a warning.
- Meme sounds shorter than 0.4 s or longer than 5 s get a **check** badge: listen to them. **trim** cuts a quiet start and end more strictly (-35 dB); it never removes the whole sound.
- Near-duplicates to keep in mind (nothing was deleted): `meme_whoosh` / `sfx_whoosh_1`, `meme_pop` / `sfx_pop_1`, `meme_boing` / `sfx_boing_1`. Prefer the `sfx_` (own, copyright-free) one when both fit.
- **Render SFX track** writes `data/renders/<script>_sfx_track.wav` (48 kHz, exactly as long as the video) to put under the video in your editor.

## Formats
Above the idea box, choose **Sus reveal** (the default: 10-15 s, something looks sus or creepy and the reveal is dumb; every sus idea uses its own format and payoff) or **Normal POV** (the comedy formats). `example.md` / `example_sus.md` are kept for reference but no longer sent to the writer. The brainstorm follows the chosen format.

## Brainstorm, cast and tools (Dec 2026)
- Brainstorm: `brainstorm.py` writes ~20 candidates, ranks them (forced ranking + verdicts) and selects 8 in code: unique format / title shape / setting / mechanic / props, 2-3 trend ideas (≥1 trending game as the setting), ≥2 Roblox-native, no format from the previous batch. Edit formats, mechanics, title shapes and settings in `idea_formats.json`. Check the last 3 batches with `python3 verify_ideas.py 3`.
- Clicking an idea sends its premise and punchline to the script writer; the script must end on that punchline.
- Cast panel (right column): the recurring characters; scripts copy their look and voice exactly.
- Under a script: other openings and titles (use), Export for Studio (JSON), Preview with voices (macOS `say` over the SFX track).
- Details and test results: `REPORT.md`.
