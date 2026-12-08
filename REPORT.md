# Unattended run: report (8 Dec 2026)

Everything below runs locally at http://127.0.0.1:7790. No new API keys or accounts. Model calls go through the local `claude` CLI as before.

**Backups made before section 1** (outside git, ignored through `.git/info/exclude`):
- `~/Downloads/roblox-v3/script-factory-data-backup-20261208/`: the whole `data/` folder
- `~/Downloads/roblox-v3/script-factory-sfx-backup-20261208/`: the whole `sfx_library/`

**Model budget used:** 5 brainstorm runs (1 aborted on purpose, 1 failed on a JSON parse) and 2 script generations. Details are under section 2.

**Commits:** section 1 has its own commit. Sections 2–8 share one commit, with a per-section message (see "Decisions to review").

## 2. Brainstorm quality and uniqueness
**What changed** (`brainstorm.py`, `idea_formats.json`)
- **Rotation:** formats from the batch right before are never offered, and formats from the previous 2 batches only when too few others are left. The rest go least recently used first. In sus mode, pov formats are borrowed when the sus formats run out.
- **Mechanic check:** every candidate names its core mechanic from a closed list of 45 (in the catalog; editable). A candidate is rejected when its mechanic matches any of the last 40 labelled ideas, an idea that became a script, or another candidate in the batch. A closed list makes "two mishearing jokes" an exact match instead of fuzzy text.
- **Motif check:** every candidate lists 1–3 key props. A candidate is rejected if a prop (or its head noun: "blue paint" ~ "paint") overlaps the batch or the last 3 batches. Recent props are also sent to the model to avoid.
- **Trends:** 2–3 trend ideas per batch, at least one with a trending **game as the setting**. Code rules:
  - a game trend becomes the idea's setting; a game that isn't the setting is rejected
  - the trend-as-speaker check is still in code
- **Roblox-native family:** 8 new formats: respawn, lag spike, obby fail, admin commands, avatar/outfit swap, server emptying, badge pop-up, building tools. At least 2 per batch.
- **Critic:** one call ranks all candidates against each other. Each candidate gets a verdict: keep, or common / familiar / predictable / no real twist / flat / random. Anything not "keep" is rejected, as is any critique text that still contains one of those words. Titles get a separate curiosity score (reject below 3); sense and safety stay as gates.
- **Selection** fills quotas first (2 Roblox-native, 1 game setting, 2 trend ideas), then the best-ranked rest. It enforces unique format, title shape, setting, mechanic and props, max 1 quoted denial and max 3 trends. The "unique other character" rule is **removed**; the brainstorm prompt now prefers the recurring cast.
- **Speed and streaming:** the 20 candidates are written by 2 model calls in parallel. Picks are saved the moment they are selected, and the page reloads the list as the job reports them, with progress text ("Writing 20 candidates…", "Ranking 17 candidates…").
  - Note: selection follows one ranking call, so the picks arrive **per pass**, not one by one. Measured: 7 ideas on screen at 99 s, the 8th at 178 s (after the refill pass), instead of all 8 at the end.
- Up to 2 refill passes ask specifically for what is missing (for example "at least 2 ideas set inside a trending game").
- Model JSON is parsed leniently: one run failed on a raw control character in a string.
- `verify_ideas.py` independently rechecks every rule above, and the table below is its output.

**Test runs (6 brainstorm runs, the budget):**
1. sus: only 2 ideas. The critic used the reject words for 18 of ~22 candidates, because my prompt told it to "say so" whenever they applied. Fixed with explicit verdicts, roughly the bottom third rejected, plus a second refill pass.
2. pov + surprise: started together with run 1; I stopped them on purpose after run 1 showed the critic problem.
3. sus: failed on invalid JSON from the model (fixed: lenient parsing).
4. pov: 8 ideas, 105 s.
5. surprise: 8 ideas.
6. sus: 8 ideas, 187 s.

The order of the final three is pov → surprise → sus, not sus → pov → surprise. The failed sus run moved to the end.

**Result of `python3 verify_ideas.py 3`** (🟥 = Roblox-native; rank = place in the forced ranking of that pass):

| # | batch | title | format | mechanic | trend | setting | rank | critique |
|---|---|---|---|---|---|---|---|---|
| 1 | 1 | POV: you hide from mom as a Christmas tree 🎄 | Avatar / outfit swap 🟥 | a disguise or outfit change backfires | – | christmas market | 5/20 | Hiding as a tree and getting plugged in is a funny escalation that reads clearly on screen. |
| 2 | 1 | POV: it's the winter jump contest and the server lags 🧊 | Lag spike 🟥 | glitch or lag freezes the moment | Adopt Me! winter update (game) | adopt me! winter update | 8/20 | The frozen mid-air gag with items piling on him is visual and funny. |
| 3 | 1 | POV: you finally fall asleep on Christmas Eve 🎁 | Callback / loop | ending loops back to the start | Christmas countdown (event) | bedroom | 2/20 | The loop ending with the cookie crumbs and the 'thx' note is a clever, rewatchable reveal. |
| 4 | 1 | POV: the parent-teacher meeting has switched sides 📝 | Role reversal | two roles swapped | – | classroom | 3/20 | The role swap is instantly clear, and the sticker on Dad's forehead is a strong visual button. |
| 5 | 1 | POV: your mom said don't touch the tree 🚪 | Loophole | rule followed perfectly but ruins everything | – | living room | 4/20 | A loophole gag where he never touches the tree, ending with Mom at the door, is clever and easy to show. |
| 6 | 1 | POV: you think the restaurant gave you the wrong table 🍽️ | The narrator is the problem | Noncha is the weird one and doesn't know | – | restaurant | 7/20 | The booster seat reveal flips his assumption, and it is easy to show and relatable. |
| 7 | 1 | POV: nobody told you Net a Fish! gives badges for that 🏅 | Badge pop-up 🟥 | an on-screen notification says the truth | Net a Fish! (game) | net a fish! | 9/20 | The 'Caught: Dad' badge is a good surprise, and Dad in floaties is a fun image. |
| 8 | 1 | POV: day 1 of being the sledding champion 🛷 | Overconfidence | bragging then instant karma | – | snow outside | 11/20 | The bragging then wiping out is a classic setup with a funny boots-only image. |
| 9 | 2 | POV: it's 6pm and the whole server leaves 🍝 | Server emptying 🟥 | everyone leaves one by one | Adopt Me! winter update (game) | adopt me! winter update | 5/14 | Everyone vanishing at dinner time is relatable, and Mom joining the empty server is a good last beat. |
| 10 | 2 | POV: you respawn right in front of the movie 🎬 | Respawn 🟥 | being stuck in an awkward pose or spot | – | cinema | 6/14 | The frozen sunglasses shadow being cheered as part of the film is a strong visual and fits 30 s. |
| 11 | 2 | POV: your little brother copies your cool walk 😎 | Copycat | someone copies Noncha | 6-7 (slang) | school bus | 7/14 | The accidental splits getting an ovation while Noncha's attempt sticks is a fun reversal, with a slightly crowded setup. |
| 12 | 2 | POV: Mom says to hold your breath at the doctor 😤 | Literal interpretation | following an instruction too literally | – | doctor's office | 1/14 | Taking an order too literally and floating up to the fan is a clear, easy-to-animate visual gag with a calm Mom as the contrast. |
| 13 | 2 | POV: when the birthday cake finally comes out 🎂 | Expectation vs reality | dream version vs real version | – | birthday party | 4/14 | Imagined glory against a pizza with candles is relatable, and the twitching eye sells it. |
| 14 | 2 | POV: day 4 of losing to a seagull 🐦 | Unexpected expert | an animal acts like a human | Net a Fish! (game) | net a fish! | 8/14 | The clipboard seagull is a funny rival and the empty bucket reads clearly on screen. |
| 15 | 2 | POV: you think one tiny bubble is no big deal 🫧 | Escalation | small problem escalating step by step | – | bathroom | 1/5 | Escalating tiny mistakes ending in a hallway full of foam with only his head and sunglasses showing is easy to understand and easy to animate. |
| 16 | 2 | POV: the gym coach yells 'warm up' 🪱 | Misheard word | mishearing a word | – | gym class | 2/5 | The 'worm up' mishearing is a clear setup, and the class hopping over him like a speed bump is a good visual payoff. |
| 17 | 3 | POV: Little Brother tries to freeze you in Ant Evolution 🐜 | Admin commands 🟥 | a prank backfires on the prankster | Ant Evolution (game) | ant evolution | 6/13 | Being carried off like a sugar cube while the brother gets the crown is a funny backfire, if the admin setup is kept short. |
| 18 | 3 | POV: the badge pops up right as Dad flips the burger 🍔 | Badge pop-up 🟥 | a parent tries to be cool | – | backyard | 3/13 | The badge exposing the takeout bag on the grill is clear, visual and instantly readable. |
| 19 | 3 | POV: when the server lags in the middle of your perfect defense 🌱 | Lag spike 🟥 | a fake-out: calm then chaos | Plants vs Brainrots (game) | plants vs brainrots | 9/13 | The pot stack burying Noncha is visual, but the lag setup relies on knowing the game. |
| 20 | 3 | POV: it's 2am and the overhead bin knocks back 🧳 | Sound in the dark | a sound or smell nobody can explain | – | airplane | 1/13 | Escalating spooky guesses pay off with a ridiculous, easy-to-show penguin passenger. |
| 21 | 3 | POV: you and your dad both show up as the mall mascot 🥕 | Wrong place, full commitment | committing to the wrong place or role | – | mall | 7/13 | Two carrot mascots with the crowd pointing at Noncha is a fun reveal, though the setup runs a bit long. |
| 22 | 3 | POV: you typed the roast in the wrong chat 💬 | Server emptying 🟥 | a message sent to the wrong person | – | inside a roblox game | 4/13 | Players quietly leaving and Mom standing there with the chat open is a strong, relatable payoff. |
| 23 | 3 | POV: you thought a matching avatar was the perfect alibi 🧁 | Avatar / outfit swap 🟥 | the wrong person gets the blame | – | birthday party | 8/13 | Two identical avatars pointing at each other with matching frosting is a clean visual gag. |
| 24 | 3 | POV: your dad says the soup is just warm 🍲 | Innocent explanation | calm explanation that can't be true | – | dinner table | 1/6 | The calm dad saying 'steam' while a periscope watches Noncha is easy to picture and has a clear, surprising reveal. |

**Checks:**

| rule | result |
|---|---|
| no format repeated within a batch | ✅ |
| no repeated mechanic across all 24 | ✅ |
| no repeated prop/motif across all 24 | ✅ |
| 2–3 trend ideas per batch | ✅ (3 / 3 / 2) |
| ≥1 trending game as the setting per batch | ✅ |
| ≥2 Roblox-native per batch | ✅ (3 / 2 / 5) |
| no critique with a reject word | ✅ |
| no trend as a speaker, titles ≤ 70 chars, max 1 denial | ✅ |
| no near-duplicates (across all 3 and vs. 63 earlier ideas + saved scripts) | ✅ |
| **no format repeated in consecutive batches** | ❌ **1 failure:** "Server emptying" is in batch 2 (surprise) and batch 3 (sus) |

**About the failure:**
- Sus mode had only 17 formats, and 16 of them were used in the previous 2 batches. So the code fell back to all formats, and selection let one from the batch right before through.
- Fixed after the run: formats from the previous batch are now excluded outright, and pov formats are borrowed when sus runs out.
- Checked **offline** with a fake model on the real history: none of the previous batch's formats were offered or chosen.
- **Not re-run live**, because that would have been a 7th brainstorm run. Please run one sus batch and `python3 verify_ideas.py 3` to confirm.

**Live follow-up (after the report, at your request): 7th run, sus, 8 ideas in 319 s, 3 passes**
- **Rotation fix confirmed live:** the new batch shares no format with the batch before it. The remaining "server_empty" message is the old pair (surprise vs. the earlier sus batch), still inside the 3-batch window.
- **New miss:** only 1 Roblox-native idea. Excluding the previous batch (5 Roblox formats) left only 3 Roblox formats, and the critic and mechanic checks took out the rest.
  - Fixed: 6 more Roblox-native formats (14 in total; plus 5 matching mechanics): trade gone wrong, chat filter, VIP door, emote at the wrong time, camera/first-person glitch, spawn point chaos.
  - When the Roblox quota is short, the refill pass now asks **only** for Roblox formats.
  - Checked offline with a fake model whose first pass had 0 Roblox ideas: the refill offered only Roblox formats, and the batch ended with 4 Roblox-native ideas and none from the previous batch. **Not re-run live yet.**
- **Verifier false positive fixed:** a script written from an idea is no longer counted as a duplicate of that idea (it flagged the Dad burger script).

**Script from a clicked idea:** I clicked "POV: the badge pops up right as Dad flips the burger 🍔" (batch 3) and generated it with loop ending on (script `20261208-165529`):
- premise kept: Dad claims "everything from scratch"
- punchline kept: a badge pops up "Ordered Takeout" and the grill lid shows a takeout bag on the flames
- Noncha's role kept: points at the sky
- Dad's look, voice and catchphrase are copied exactly from the cast file
- 0 validator warnings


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

**Test:** script `20261208-165529` came with 3 openings and 3 titles, and all titles pass the validator.
- "use this" on opening 2 swapped Scene 1's camera and dialogue ("Bro. BRO. Look at him.", Noncha's catchphrase). "use" on title 2 swapped the Title line. The validator still said "✓ all rules OK". I then restored the original text.
- Loop ending: Scene 7's camera is "Same medium-wide shot as Scene 1 … so the end cuts straight back into Scene 1", and the chatter bed comes back to match.
- Export: 7 scenes, 12 audio cues, cast Noncha + Dad. An old-format script gives the 422 with "no Cast block", "a Dialogue line has no speaker"…
- Not clicked in the browser: the Export **download** itself. It only builds a Blob from the same JSON; I didn't trigger file downloads while unattended.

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

## Skipped / reverted
- Nothing was reverted. Nothing needed a stub: `say` works locally.
- Found in the final check and fixed: the page itself returned 404 when opened with a query string (`/?x=1`). Fixed: commit "final check fixes".
- The live retest of the rotation fix was skipped for budget (see section 2).

## Decisions you should review
1. **Commits:** sections 2–8 are **one commit** (`dc1ce82`) with a per-section message, not seven.
   - Why: the brainstorm test runs take 2–4 minutes each and must not be interrupted by a server restart. So I built and tested sections 3–8 on a second server instance (port 7791) while the runs went on.
   - The sections share `server.py` and `index.html`, and I couldn't split the hunks reliably without interactive git.
   - Section 1 has its own commit (`8aa6bb0`); the earlier brainstorm pipeline is `204879d`.
2. **Big Sister and Dad** in `cast.default.md` are new looks (not from your scripts). Change them in the Cast panel.
3. **Sus mode borrows pov formats** when the sus formats run out under rotation. The alternative is smaller sus batches.
4. **The critic decides the reject verdicts**, but only for roughly the bottom third. Rejected candidates and the reasons are in `data/brainstorm_log.json`.
5. **New `meme_augh` is Plankton's "augh"** (4.4 s). Listen to it; the old 9.6 s file is in the SFX backup folder if you prefer it.
6. Each test brainstorm left its 8 ideas in the Ideas list (not pinned). Use "clear unpinned" if you don't want them. They stay in the history either way, so they won't come back.
7. Section 3 badges: old scripts written before the Cast/Time format show many open checks (the Christmas-tree one: 13). That is expected.

## Files and data
- New: `brainstorm.py` (rewritten), `idea_formats.json` (+8 Roblox formats, 45 mechanics), `verify_ideas.py`, `cast.default.md`, `REPORT.md`
- New data files (all in `data/`, git-ignored): `idea_history.json`, `brainstorm_log.json`, `script_meta.json`, `extras/`, `cast.md` (only after you edit the cast), `calendar.json`
- Test scripts I generated: `20261208-163601` (art teacher) and `20261208-165529` (Dad burger)

