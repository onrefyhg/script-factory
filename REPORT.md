# Unattended run: report (8 Dec 2026)

Everything below runs locally at http://127.0.0.1:7790. No new API keys or accounts. Model calls go through the local `claude` CLI as before.

**Backups made before section 1** (outside git, ignored through `.git/info/exclude`):
- `~/Downloads/roblox-v3/script-factory-data-backup-20261208/`: the whole `data/` folder
- `~/Downloads/roblox-v3/script-factory-sfx-backup-20261208/`: the whole `sfx_library/`

**Model budget used:** 5 brainstorm runs (1 aborted on purpose, 1 failed on a JSON parse) and 2 script generations. Details are under section 2.

**Commits:** section 1 has its own commit. Sections 2–8 share one commit, with a per-section message (see "Decisions to review").

__BRAINSTORM__

## 1. Idea data reaches the script (bug)
**What changed**
- Idea cards show:
  - title
  - premise
  - a collapsible "punchline ▸"
  - Noncha's role, in small muted text
  - tags: format · trend · rank
- Old ideas without these fields still render the old way (title + role). Checked with the 2 old ideas still in the list.
- Clicking an idea:
  - fills `#idea` with the title, premise, punchline and Noncha's role
  - switches the format pill to the idea's mode
  - sends `idea_id` with `/api/generate`
- If you replace the text with your own idea (the idea's title is no longer in the box), the `idea_id` is dropped.
- The server loads the full idea from `ideas.json`, or from the history if it was dismissed since. It adds a block to the script prompt:
  - title, format and its structure
  - premise
  - the punchline, marked as a hard requirement for the last shot
  - Noncha's role, setting, main character
  - trend, with its role (game = setting)
- Which idea a script came from is saved in `data/script_meta.json`.

**Test:** I clicked "POV: the art teacher steps out for two minutes 🎨" and generated it (script `20261208-163601`). The premise (one blue brush, the teacher walks out) and the punchline ("2 minutes later": everything painted blue, Noncha hiding the brush) are both in the script. 0 validator warnings.

## 3. Script validator everywhere
**What changed**
- `POST /api/scripts/:id/validate` uses the same `script_check` that generate and change use. It takes an optional `{text}` to check unsaved text.
- The script is checked when it is opened and after each autosave. Results go to `#warn`; a clean script shows "✓ all rules OK" in muted green.
- The saved scripts list has a badge with the number of open checks.
- The format line is now `Video length: <n> seconds`, the actual length, in both examples and the layout rules.
  - The validator warns when the stated length and the end of the last scene differ by more than 0.5 s.
  - Old scripts that say "Maximum video length" still parse.
  - `rules.default.md` keeps "Maximum video length: 30 seconds", because that line is a rule.

**Test:** in the browser:
- opened a clean script → "✓ all rules OK"
- broke its title → after autosave: "Check: Title does not start with “POV:”", and the list badge showed "1 check"
- restored the title → back to OK

The old Christmas-tree script shows "13 checks". It was written before the current format. No console errors.

## 4. Recurring cast ("character bible")
**What changed**
- `cast.default.md` holds 6 characters, each with look, voice, personality and an optional catchphrase:
  - Noncha, Little Brother, Big Sister, Mom, Dad, Best Friend
- Seeds:
  - Noncha's look comes from your scripts.
  - Little Brother, Mom and Best Friend come from looks already used in saved scripts.
  - Big Sister and Dad are new defaults. **Please review them.**
- The **Cast** panel sits under Rules: collapsible, autosaves to `data/cast.md`, and has "reset to default". Rules and Cast now share one autosave helper.
- Script prompt: copy a cast member's look and voice exactly; invent a character only when needed and mark it "(new)" in the Cast block. The validator and the export ignore "(new)" when matching speakers.
- Brainstorm prompt: prefer the cast (names + personality).

**Test:**
- the panel loads and saves
- the prompt text was checked by printing it
- the script generated in section 2 used the cast; see the result there

## 5. Script output upgrades
**What changed**
- **Hooks + titles at no extra cost:** the generate call asks for an `===EXTRAS===` JSON block after the script with:
  - 3 alternative openings (line ≤ 6 words + first shot)
  - 3 titles in different styles

  The server strips it from the script and saves it to `data/extras/<id>.json`.
- **Under the script:** "Other openings" with **use this**, which swaps Scene 1's Camera and first Dialogue line. "Other titles" with **use**, which swaps the Title line. Each title is validated (POV:, emoji, hashtags, ≤ 100 chars), and any problems show under it.
- **Loop ending:** a checkbox next to Write script adds a rule that the last shot must cut seamlessly back into the first.
- **Export for Studio:** `GET /api/scripts/:id/export` returns:

  ```
  {title, description, cast[{name, look, voice, new}], setting,
   scenes[{n, name, t0, t1, camera, fov, action, lines[{speaker, text, tone}], sounds[]}],
   audio_track[]}
  ```

  A script that can't be parsed cleanly gets a 422 with the list of problems, shown next to the button.

**Test:** __S5TEST__

## 6. UI fixes
**What changed**
- Scenes view: each row is a grid (120 px label column + text). Long speaker names no longer run into the text.
- Trends:
  - grouped by type (Games / Slang / Memes / Events) with small headers
  - each chip has a real select button and a real ✕ hide button (keyboard reachable)
  - "hidden (n) · show" lists hidden trends with ↺ to unhide (`POST /api/trends/unhide`)
- Saved scripts: the latest 5, plus "show all (n)". A search always shows every match.
- Rules collapse: uses `matchMedia` and follows the window when it is resized.
- Render, SFX add and "search again" have the same cancel link as brainstorm.

**Test (browser):**
- Trends: the four groups show; hid "rage bait", then "hidden (1) · show", then ↺ brought it back; a trend can still be selected.
- Saved scripts: "show all (9)" toggled correctly, with the list temporarily padded to 9.
- Scenes: the label ends at 159 px and the "Little Brother" line starts at 169 px.
- Rules: open at 1440 px, closed at 1024 px, live on resize.
- No console errors.

## 7. SFX library
**What changed**
- The first trim keeps the untouched file as `<id>.orig.mp3`. **undo trim** copies it back and removes the `.orig` copy.
- Duplicates, not deleted. Each got a note (shown to the model in the sound list) and a `comedic` / `neutral` tag:

| meme (comedic beat) | sfx (neutral) |
|---|---|
| meme_whoosh: "comedic whoosh for a joke beat" | sfx_whoosh_1: "neutral transition whoosh for camera moves" |
| meme_pop: "cartoony comedic pop for a joke beat" | sfx_pop_1: "neutral UI/appear pop" |
| meme_boing: "comedic boing for a silly fall or bounce" | sfx_boing_1: "neutral light bounce" |

**"Search again" once for each flagged sound.** The old file was kept in memory and restored unless the new length was plausible (0.4–5 s):

| sound | old length | new candidate | new length | result |
|---|---|---|---|---|
| meme_huh_cat | 0.30 s | huh-cat-21280 | 5.80 s | restored old (too long) |
| meme_cartoon_slip | 0.20 s | cartoon-slip-and-fall-27140 | 1.60 s | **kept new** |
| meme_oof | 0.35 s | minecraft-damage-6455 | 0.26 s | restored old (too short, and not the Roblox oof) |
| meme_pop | 0.25 s | pop-sound-effect-51934 | 0.14 s | restored old (too short) |
| meme_discord_notification | 0.33 s | discord-notification-remix-17051 | 18.46 s | restored old (too long) |
| meme_augh | 9.58 s | plankton-augh-12944 | 4.43 s | **kept new** (Plankton's "augh": listen to it) |

**Test:** trim then undo trim on meme_augh: the file is byte-identical afterwards (same md5) and no `.orig` is left. A second undo gives the error "there is no original to go back to". The notes show up in the prompt's sound list.

## 8. Voice preview + content calendar
**Voice preview (works locally, no stub needed)**
- **Preview with voices** speaks every dialogue line with the macOS `say` command, one voice per speaker.
  - Voices are guessed from the name: mom, sister, teacher → female; grandma and grandpa get their own voices.
  - Speech is at 150 words per minute, which is 2.5 words/s, the validator's rate.
- Each line starts at its scene's start time. A second line in the same scene waits for the first.
- The voices are mixed over the SFX track into `data/renders/<id>_preview.wav`, with an inline player.
- Lines that would start after their scene ends are listed as a warning.
- It does **not** mark the script as "rendered".

**Test:** the art-teacher script gave a 12.3 s preview (Teacher: Flo, Noncha: Fred). It plays in the page.

**Content calendar ("Week" tab)**
- Scripts are grouped by status: written / rendered / animated / posted. Each has a status dropdown, a posted date and a YouTube link field. All are saved to `data/status.json` and `data/calendar.json`.
- Setting a posted date moves the script to "posted". Links must start with http(s).
- The header shows counts for the last 7 days. Clicking a title opens the script.

**Test:** set a posted date → the script moved from "written (3)" to "posted (1)". The link "notalink" was refused with a message. Afterwards I put that test script back to "written" with no date.

__DECISIONS__
