# Fast New ideas, no ads chip, no copied examples: report (10 Dec 2026)

Backup before this round: `../script-factory-data-backup-20261210d/`. Nothing in `data/` changed: after the tests and the server
restart, `data/` is identical to the backup. **No model calls and no ElevenLabs calls were made.** Tested with the fake `claude`
CLI on a scratch copy (port 7791).

## Why your New ideas took 6 minutes
The log of your run (10 Dec 16:19): 4 calls one after another, 372 s, 44 candidates, only 5 kept. Most rejections were not
duplicates but strict form checks: 9 titles over 70 characters, 8 titles not in the exact "says/whispers '…'" form, props or
payoff labels used in recent batches, and "same character + the word 'night'" against a saved script. Every miss started a
new call, so the waits added up.

## New ideas: one call (brainstorm.py)
- **One call** asks for 14 candidates (6 for a ↻). The code checks them all, then picks the 6 **most different**
  (`pick_most_different()`).
  - **Hard (never on one screen):** same format, same kind of reveal (normalised label or topic), setting, speaker, a shared
    key word in the sus line, or a near-copy.
  - **Soft (a penalty, so the most different one wins):** same him/her/them, same kind of dark, similar payoff, same trend,
    a reveal used in the last 2 batches, a prop used recently, a title over 70 characters.
- **Fewer than 6 survive:** 2 extra calls start at the same time (in parallel, one round only), then the picking runs again.
  With the fake model: first call 11.4 s, both extra calls 7.4 s side by side, 18.9 s in total.
- **What is no longer a hard reject in this fast path:**
  - titles up to 85 characters (over 70 only ranks lower);
  - any title that quotes the sus line;
  - recent props or payoff labels;
  - the "same character + word" check against scripts.

  Still hard: hard-limit / pain words, sus line over 8 words, near-copies of the last 50 ideas or a script title, and copies
  of examples.
- **The prompt now:**
  - gives the title form and max length;
  - lists the words that always get an idea thrown away (in the oven / fridge / freezer, stopped breathing, scream…);
  - asks for short fields, so the answer is shorter and faster.
- **↻ uses the same path:** 1 call for 6 candidates, picks the best one that is unique against the other 5. Only when none
  fits, 2 calls in parallel.
- **The log** (`data/brainstorm_log.json`) now has per brainstorm:
  - every candidate title and how many passed the checks;
  - every reject with its stage (check / pick) and reason;
  - the chosen ideas and their penalties;
  - each call's size, time and error;
  - the total seconds.

  A brainstorm that fails is logged too.

## No copied examples
- `copies_example()` rejects a sus line that is too close to an example line from the prompt or the page:
  - the prompt examples: "he won't wake up", "getting rid of him", "he has to go tonight", "dig deeper, he can't be found",
    "nobody can know I still do this", "he screams when I touch him", "nobody can hear him scream";
  - the old placeholders: "he won't wake up till spring", "it's about the garden tortoise".
- A line counts as a copy when it shares 2 key words or a key phrase with an example, or 75% of its words.
  - Tested: "push it deeper, it won't wake till spring", "he has to go tonight, okay?" and "dig faster, he can't be found"
    are rejected.
- The "+ own idea" placeholder is now "Your idea…".

## Never old ideas (server.py, index.html)
- New ideas empties the screen at once on the server; only ideas of the new batch are saved.
- The page has **no time limit** for New ideas:
  - the spots say "coming…", then "still coming…" after 75 s;
  - the page keeps polling until the job ends, and late ideas drop into the spots without a reload;
  - the button shows the seconds and how many drafts came in.
- If the job fails, the spots show the error with **retry** (and the ↻ per spot). No old ideas come back.
- After a reload the page picks a running New ideas job up again (`GET /api/ideas/job`).

## ⚠ ads chip removed
The chip, `ad_risk()` in script_check.py, the `/api/ad_risk` endpoint and the title flag in Alternatives → Titles are gone.

## Not sure about / open
- **Real speed is not measured.** The fake model answers in seconds. One real call for 14 short ideas should take ~30-60 s
  (it was ~90 s per call with longer fields), but that needs one real run to confirm.
- On screen now are still the 5 ideas from your slow run, including the copied "push it deeper, it won't wake till spring".
  They go with the next New ideas.
- Picking is "most different" by rules, not by quality: no ranking call (that would double the time).

# Simpler Scripts page: 6 unique ideas: report (10 Dec 2026)

Backup before this round: `../script-factory-data-backup-20261210c/`. Nothing in `data/` changed: after all tests and the server
restart, `data/` is identical to the backup. **No model calls and no ElevenLabs calls were made.** The brainstorm was tested with
a fake `claude` CLI (fixture ideas, streamed line by line) on a scratch copy of the app and its data, on port 7791.

## What the page shows now
Header (Scripts / SFX library / Settings), one direction input + **New ideas**, exactly 6 idea cards (2 columns, 1 on mobile),
**Write N scripts** when cards are selected, a collapsed **+ own idea**, the Writing queue (only while something runs) and the
scripts list with search and the script view. Nothing else.
- Gone from the UI: step numbers (headings and header links), the Direction label and its helper text, the Trending this week
  bar, pin ☆/★, the dismiss "Why not?" popup, "clear unpinned", the tick hint, the Cmd/Ctrl+Enter label, the big Your idea box
  and "click an idea to copy it". The empty scripts list now just says "No scripts yet."
- A card is title + ⚠ ads chip, one-line situation and the sus line. Click (or Enter/Space) selects it (blue border).
- **New ideas** shows 6 skeleton cards; the new ideas fill them as they pass the checks. Then the 6 new ones are on screen.
- **↻** on a card replaces only that idea, in the same spot; the new one must differ from the other 5. Two ↻ at once run one
  after the other on the server, so the second one sees the first one's new idea.
- **ideas.json holds only the screen** (max 6, no 7-day expiry any more). When a selected idea is written, or fewer than 6
  pass, its spot stays empty (dashed) with a ↻ that fills it (`POST /api/ideas/fill`). An old idea never slides in: it was never
  checked against the others. Older ideas live in the history for the no-repeat check.
- A page load never writes ideas.json. The 4 extra ideas stored from before this change (10 → 6) leave the file with the first
  New ideas (all 10 are already in the history).
- **+ own idea** opens one input + Write (Enter works too); it writes through the same full gate as before.
- Trends still feed the brainstorm on the server (`visible_trends()`), and they still refresh by themselves when older than 3 days.
- Kept: the B key starts New ideas (it was there before).

## Uniqueness (brainstorm.py)
`fast_run()` now aims at 6 (`FAST_TARGET`) and asks the model for more than it needs (14 for 6, 5 for a single ↻).
Every idea on screen must differ from every other one (`batch_conflict()`) on:
- format;
- mechanic: near-identical labels count as one (`same_mechanic()`: "the reason is dumb" = "the real reason is dumb");
- what the reveal is about (`reveal_topic()`: pet/animal, surprise/present, food, toy/costume, school/show, game, plant,
  decorations): "the plan was about a pet" and "the secret was about a pet" can't share a screen;
- setting;
- who says the sus line (normalised to a cast role);
- the sus line's key words: no shared dark word at all ("stopped moving", "bury", "gone"…), neutral verbs like keep/make excepted;
- who it is about: at most one line about "him", one about "her", one about "them";
- the kind of dark (body, burying, deleting/gone, getting rid of, locked away, silencing, cooking): one of each.

Against the past (`echoes()`): a sus line that reuses a two-word key phrase or the same idea as one of the last 50 ideas or any
saved script title is rejected; the old title / premise / payoff checks against the whole history still run. The prompt asks
for all of this and says "variety means other mechanics, not softer lines"; the dark/extreme sus rules are unchanged.
If fewer than 6 pass, another round runs (max 4 rounds), with the ideas already chosen in the prompt. If a later round fails,
the ideas that already passed are kept. A ↻ uses the same code with the 5 other cards as fixed neighbours.

Review round tested on the scratch server too: a written idea leaves an empty spot (no slide-in), ↻ on the spot fills it, two
replaces sent at once both finished with no conflict on screen, and a fill with no model answer shows a toast and the empty spot again.

Tested with fixtures: one round gave 6 unique ideas and rejected a second Big Sister line, a second "her" line and a
"stopped moving" echo of the history. A first round of only clashing ideas (all Mom, two "her", same format) triggered a second
round, which completed the 6. ↻ gave one idea that differs from the other 5. A round that fails after 1 good idea keeps that idea.

## ⚠ ads chip (script_check.py)
`ad_risk()` has new categories, so the same kind of dark gets the same chip:
- implied death / a body that doesn't move ("stopped moving", "won't wake up", "the body", "cover him up", "dead");
- burial ("bury", "grave", "dig a hole");
- silencing someone ("your brother silent", "shut him up", "keep her quiet");
- getting rid of / deleting a person ("deleting Noncha", "get rid of him", "he has to go", "make him disappear");
- restraining someone ("tie him down", "hold her down", "lock him in");
- cooking or eating a person.

On the 10 stored ideas: both "stopped moving", "bury him before the frost", "bury the queen", "silent by Friday", "deleting
Noncha" and "tie him down" are now flagged next to "keep him under" and "sign here for the head". Only "hold still, I'll get him
in one go" has no chip. Harmless titles ("he has to go to school", "shut up and dance", "delete your account") stay clean.
It is still only a chip, never a block.

## Server (server.py)
- `make_ideas()` saves new ideas in arrival order; at the end ideas.json is only the new batch. `GET /api/ideas` returns the
  first 6 (`IDEA_SHOW`) and is read-only.
- New `POST /api/ideas/<id>/replace` and `POST /api/ideas/fill` (jobs) → `replace_idea()`, one at a time (`REPLACE_LOCK`):
  the old idea goes to the history as shown (not dismissed).
- Pin, clear and dismiss endpoints still exist but the page no longer uses them.

## Not sure about / open
- **Stricter = more rounds.** Six ideas that differ on seven points (one speaker each, one "him") is a lot to ask. When the model
  keeps repeating Mom + "him", a batch takes 2-3 calls instead of 1. Not measured on the real model.
- **Trends only refresh at server start** (when older than 3 days); the refresh button is gone from the page. A server that runs
  for more than 3 days keeps the old trends until it restarts.
- The Writing queue keeps a finished item visible for 30 minutes (as before); it is hidden when nothing ran recently.
- The ad chip is still a keyword list: "hold still, I'll get him in one go" (implied) is not flagged.

# Review fixes: frontend, security, quality checks, variety, title flag: report (10 Dec 2026)

One commit per section (A-E). Backup before this round: `../script-factory-data-backup-20261210b/`. Nothing in `data/` was
changed: after all tests `data/` is identical to the backup. **No model calls and no ElevenLabs calls were made.** Everything
was tested in code (a scratch copy of the data and a fake model) or in the page with the writes stubbed out.

## A. Frontend (commit 8da62e8)
- **Openings → use this** now also updates the title when the title quotes the old Scene 1 line. Only the quoted words change;
  the emoji and hashtags stay.
  - When it can't, a toast says "Title still quotes the old opening". That happens when the title quotes a close variant, or
    when the result would pass 100 characters.
  - Scene 1's Time line is never touched. A toast warns when the new line needs more time than Scene 1 has (~2 words/s).
  - Tested on the cart script with all 3 openings, e.g. 'nobody gets him out tonight' → 'don't let anyone see him'.
- When the new opening has another speaker than the one the title names ("Mom says…" with Dad's line), a toast says so.
- Judgment call: Scene 1 is never stretched automatically (that would shift every later scene and cue in the page). A warning
  toast asks you to make it longer.
- **run()** takes the status and progress elements of where it was started.
  - Write script reports under "Your idea" and in the Writing step.
  - Change and "use this version" (Checking) show their progress bar, cancel and messages inside the script view, under the
    Change box.
- **wait()** survives up to 5 failed polls in a row, with backoff. Only a real job state "error" fails at once.
  - Tested: 3 failures then done → done. 5 failures → "lost contact with the server". Job error → fails after 1 s.
- **Pending deletes stay hidden.** A dismissed idea or a deleted script stays out of every re-render until the delete is sent,
  or comes back on Undo or when the delete fails. Tested with a stubbed DELETE.
- The **"2 Writing"** link in the header only shows while something is writing (the same rule as the section).
- Small ones:
  - B does nothing while Settings is open.
  - Pin/dismiss show on touch screens.
  - The SFX list survives null tags, source, URL or length (the server too).
  - Copy failures show a toast.

## B. Server security (commit f8d0a39)
- POST, PUT and DELETE with an Origin header other than `http://127.0.0.1:7790` or `http://localhost:7790` get a 403.
- POST and PUT need `Content-Type: application/json` (415 otherwise), so a plain form or text POST from another site can't start
  a paid job.
- There is no OPTIONS handler and no CORS header, on purpose: a cross-site preflight fails.
- The server already listened on 127.0.0.1 only; that is now commented in the code.
- Tested with curl, on a path that doesn't exist only:
  - foreign Origin → 403;
  - `Origin: null` → 403;
  - text/plain → 415;
  - JSON from the page's own origin → reaches routing (404);
  - OPTIONS → 501.
  The page's own PUT and DELETE still work.

## C. Script quality (commit f7708ea)
- **Required fields.** A script without a " Loop: yes/no" line now fails the loop check. FOV per scene was already a check.
  - The repair prompt says how to add both, and the layout template asks for the Loop line.
  - On your scripts: "he never stood a chance" (173550) fails both (no Loop line, no FOV in any scene). The other two pass.
- **Export** always returns 200 with a `warnings` list. That list is about missing FOV, Loop, Title, Description, Setting or
  audio track.
  - The page shows the warnings under the actions and leaves them out of the downloaded Studio file.
  - All 3 scripts export: 173550 with 2 warnings, the others with none.
- **Cast keeps its role.** "Characters fit the place" (section 7 of the last round) now also has a code half:
  - a job the cast sheet gives nobody (manager, teacher, cashier, nurse, …) needs a "(new)" side character;
  - a family member in a classroom without a (new) teacher fails.
  - The model question also says the Title and Description must not call a cast member by another job.
  - Result on your scripts: the cart script fails ("a manager who stays very calm" is Mom), and the snail script fails (Mom
    alone in a classroom after class).
  - Two alternative titles of the cart script are flagged as well ("the manager", "the store manager").
  - Kept out on purpose (tested on fixtures, they pass): siblings in a classroom (only Mom, Dad, Grandma and Grandpa need a
    reason), place names like "the dentist's waiting room", a game "boss", and a recurring non-family cast member such as a Teacher.
- **Extras for every script.**
  - After a script is saved, changed or swapped for another version, any missing extras (pinned comment, openings, titles) are
    made with one short model call. Extras that already exist are never replaced.
  - Older scripts without extras show "· generate extras" in the Upload box and in the empty Openings/Titles tabs. It runs only
    on a click.
  - All 3 current scripts already have extras, so I tested this with a fake model on a scratch copy, and in the page with a
    stubbed response.

## D. Variety (commit 19573f7)
Your 3 scripts all follow one template: snap zoom + sting → … → record scratch on the reveal → vine boom on the re-sus. That came
from several places at once, and each one is changed:
- **The variety check** (section 6 of the last round) now also reads each script's:
  - reaction shot;
  - reveal sound;
  - re-sus sound;
  - beat structure, including where the big sound sits.

  It compares them with the last 10 scripts:
  - reveal sound ≠ the last 3;
  - re-sus sound and reaction shot ≠ the last 2;
  - structure ≠ all of the last 3.

  The writer, the brainstorm and the tournament ranking get the same list, including how often each reveal and re-sus sound was
  used in the last 10. The ranking now counts "repeats the recent scripts" against a version.
- **Structure may vary.**
  - Noncha's action beat is optional (the beat check allows it to be missing).
  - The reaction may use any framing, not only a close-up or snap zoom with a sting.
  - The big sound may sit on the reveal OR the re-sus (a silent reveal is fine).
  - The writer's sus rules, the format beats and the style-example blurb say this too.
  - The sound example no longer shows `meme_vine_boom` as "the punchline".
- **Style examples** (`sus_examples.md`): 3 reaction shots now differ (slow push-in, wide hold, his POV through the fence).
  One reveal plays almost silent, with the big sound on the re-sus, and one record scratch is gone.
- **Brainstorm:**
  - Near-duplicate sus lines are rejected, within a batch and against the history: two or more shared content words, e.g.
    "he finally stopped moving" / "he stopped moving".
  - A batch keeps at most 2 lines of each kind of dark: a body, burying, deleting/gone, getting rid of, locked away, silencing,
    cooked/eaten.
  - The prompt asks for that mix.
  - Tested with your current ideas as a fixture: the second "stopped moving" idea and a third burial idea were rejected.
- 24 meme sounds are available, so "a different reveal sound than the last 3" is easy to satisfy. It is a sound swap, which is
  cheap to repair.

## E. Title flag (commit 2936080)
- `ad_risk()` flags titles that may get limited ads:
  - drowning / not breathing;
  - a body part cut off or handled as an object;
  - killing / a dead child;
  - explicit killing words.
- It never blocks or softens anything. A small "⚠ ads" chip with the reason in its tooltip shows on idea cards, alternative
  titles and the script's Title row.
- 2 of your current ideas get it: "keep him under till the fizzing stops" (drowning) and "sign here for the head" (body part).
- "too far for the title" is a new dismiss reason, next to "unsafe".

## Not sure about / open
- **Possible false positives.** The ad flag and the role check are keyword lists, so they can be wrong both ways. For example,
  "your sister says 'the kid is dead weight'" gets the chip. They are flags and rules the repair can fix; they don't block a
  write by themselves.
- **More red on old scripts.** Because the variety and role checks are stricter, an old script shows more failed checks when it
  is scanned again. New scripts pay that cost as a repair round. Whether it raises the time per script needs real model runs:
  not measured.
- **Extras edge case.** If all saved alternative titles of a script contain blocked words, the page shows "generate extras", but
  the call won't replace the stored titles (data is never overwritten), so nothing changes. None of your scripts has this case.
- **Server restarts.** I restarted the server 4 times. Each time the queue was empty and the trends were less than 2 days old,
  so no trend refresh started.

# Fast ideas, pick-then-write, one-column UI: report (10 Dec 2026)

Principle: ideas are cheap and fast; the heavy quality work only runs for ideas you tick.
Backup before this round: `../script-factory-data-backup-20261210/`. No saved script, rule, pinned idea or trend was deleted.
**At your request, I made NO model calls after you asked me to stop.** Everything below was tested in code, with a fake model,
or in the page without generating anything.

## What happened before the work started
- **The morning queue was lost.** 5 scripts were queued this morning (spider, "tie him down", delivery guy, cooler, "deleting
  Noncha"). The spider failed again after 3 attempts. While "tie him down" was on its 3rd attempt, the server process died
  during a timing test of mine (my shell call ended with exit code 144). That took the 3 waiting items with it. Nothing
  half-written was saved: only passing scripts are ever saved. Those ideas are still in the list, so you can tick them again.
- **ideas.json was emptied (10:43, the same moment).** The likely cause: the file was read while it was half-written, the read
  failed, and it was then saved as an empty list.
  - Fixed: ideas, meta and history are now written atomically (temp file + rename), and an unreadable ideas.json is never
    overwritten.
  - The 10 ideas are back, restored from the brainstorm output and the history.
- **The CLI sign-in expires between 12 and 15 Dec.** Run `claude auth login` before then, or writing stops.
- **Model calls retry.** A failed CLI call is now retried up to 3 times. Yesterday's cooler script died on a single failed call.
  The CLI also starts without MCP servers or skills, and without reading stdin (it used to read stdin into the prompt).

## 1. No more Sus / Normal split (commit e0866b4, together with section 2)
The toggle is gone from the page, localStorage and the API; everything is sus. The button says "Brainstorm ideas".
Old pov ideas and scripts are left as they are.

## 2. One Direction box
At the top: label "Direction" and the requested placeholder. It is remembered and sent to both the brainstorm and the writer.
The writer gets it as "Direction from the user".

## 3. Fast ideas (commit 47a4112, together with section 4)
- A brainstorm is one streamed model call (Sonnet, effort low) for 12 candidates, with JSON Lines output.
- Filters are in code only:
  - dedupe against the history and saved scripts;
  - format rotation (the last 2 batches' formats rest);
  - recent payoffs and props;
  - banned, hard-limit and pain keywords.
- No critic, no ranking. Below 8 survivors there is one quick top-up call.
- Every idea that survives shows up as soon as it streams in (skeleton cards while waiting), and the button shows the
  elapsed time.
- **Speed, measured before you stopped me** (a test outside the page):
  - The first idea took 55-60 s and a full batch 140-150 s. That is far from the 30 s target.
  - The CLI itself starts in about 3.5 s, and a tiny prompt answers in about 1.5 s.
  - So the delay is the model's time before its first line with this ~12k-character prompt.
  - Caveat: those runs overlapped with the queue's own calls, which may have slowed them down.
  - The next lever is a much shorter prompt (fewer formats, shorter avoid list). I did not test that, to save your tokens.
- The keyword filter already caught pain/abuse lines from those test batches ("stop fighting, you're going in the bag",
  "hit him harder").

## 4. You pick, then the heavy work starts
- "Make 5 scripts" and the automatic top-3 writing are gone. Nothing is written unless you ask.
- Each card has a checkbox, and with 1 or more ticked "Write N scripts" appears. Clicking the card text puts the idea in
  "Your idea" for tweaking.
- The queue runs 2 scripts at the same time, each through the full gate.
- Each item shows waiting / writing… / checking… / repairing… and the elapsed time, then "script ready" (click to open) or
  "couldn't make it". The time per phase goes to `data/logs/gate.log`.
- An idea leaves the list once its script is saved.
- Tested with a fake writer: 3 items, 2 ran at once, the phases were timed, and the failure path worked.

## 5. Script speed (commit 220492c)
- **Timing in code.** When the measured speech doesn't fit a scene, the scene is stretched and the later scenes and audio cues
  shift, as long as the video stays ≤ 22 s. This needs no model call. "Dialogue fits its scene" was the most common reason
  for a repair round.
- The writer is told the real speaking rate (about 2 words/s).
- **Model checks run at the same time:**
  - the title and explain-after-punchline checks on Haiku;
  - the joke, the not-guessable guess→check chain, the re-sus check and the rest on the strong model.
  - Hook length and catchphrase were already code checks.
- **Fail fast.** If the tournament winner is too long, unsafe, breaks a hard limit, has the wrong scene count or names the
  map, repairs are skipped and a fresh attempt starts.
- Whether this reaches ≤ 3 min is **not measured yet** (needs model calls).

## 6. Variety between scripts (commit 6f85c05)
- Code reads each script's:
  - "nobody" count and hook;
  - main other character;
  - reaction gag;
  - light mood and the sfx_bed_drone bed sound;
  - Noncha's action;
  - title emoji.
- The new "variety" check compares these with the last 5 saved scripts, using your rules (nobody max once and not in the hook
  if one of the last 3 hooks had it; character ≠ the last 2; gag ≠ the last 3; mood/drone/action ≠ the last 2; emoji ≠ the last 2).
- The writer and the brainstorm get the same "already used" list.
- Run on your saved scripts:
  - the cart script fails 6 of these rules (nobody 2×, nobody in the hook, Mom again, sunglasses slip again, red flicker
    again, 👂 again);
  - the snail script fails "nobody 2×".

## 7. Characters fit the place (commit 48f9620)
- New model check: "every character has a reason to be in this setting". Family stays family; a store worker, teacher or
  delivery person is a new role marked "(new)", or the story moves home.
- The writer gets the same rule.

## 8. Dark, but the right kind (commit e7f8b98)
- Dark means death, gone, buried, deleted, hidden. It never means pain, torture or abuse.
- A pain keyword list (scream, cry, beg, tie him up/down, stop fighting, hit/beat him, when I touch him, …) is used in:
  - the hard-limits code check;
  - the brainstorm filter;
  - the alternative titles, openings and pinned comments (the offending ones are dropped).
- The writer, the brainstorm and the model hard-limits question all say it.
- The staging rules no longer push red flicker + sunglasses drop.
- On the cart script, hard-limits now fails on "scream, screams, when I touch him".
- One of your current idea cards, "Dad says 'tie him down, he keeps running off'", would no longer pass the brainstorm filter.
  I left it in your list.

## 9. Re-sus must be darker (commit 217e995)
- The re-sus check is now its own call. It sees ONLY the hook moment and the re-sus moment side by side, never the reveal.
- It passes only when the re-sus is at least as alarming out of context AND is visibly shown on screen.
- Its prompt names "your turn next weekend" as an example that is not darker.
- Not run on the model yet.

## 10. Leftover scan badge (commit 52da585)
- The current page and server have no badge or "view the scan" anywhere: no "28/28" in the code or data.
- What you saw was a page loaded before the previous round removed it.
- I deleted the dead `badge()` function. The page was already sent with no-cache.

## 11. UI / UX (commit dc0b18e)
- One column (max 900 px) in workflow order, with step labels "1 Ideas · 2 Writing · 3 Scripts" in the top bar:
  1. Direction + Brainstorm, with "Trending this week ▸" collapsed underneath. A trend chip goes into the Direction; hide ✕
     and refresh stay inside.
  2. Ideas: 2-column cards with checkboxes, then Write N scripts, then "Your idea" + Write script.
  3. Writing: only visible while something runs, or for 30 min after.
  4. Scripts: list with vote, date and search. A click opens a full-width script view (← All scripts):
     - an Upload box (Title, Description and Pinned comment, each with Copy);
     - scene cards with a timeline (Edit text switches to the raw text);
     - an action bar with Export for Studio (primary), Copy script, Audio (Render SFX, Preview with voices) and 👍/👎;
     - Change something;
     - Alternatives, collapsed, with tabs Other versions · Openings · Titles.
- Rules and Cast sit in a ⚙️ Settings drawer, with the optional soft sound (off by default).
- Notifications: a toast when a queued script is ready or failed (click opens it), and "(N ready) Noncha" in the tab title.
- Deletes (scripts, ideas, sounds, rules/cast reset) have no pop-up: an 8 s Undo toast instead. The delete is only sent after
  8 s, or when the page closes.
- Keys: B = brainstorm (not while typing), Cmd/Ctrl+Enter in Direction or Your idea = write, Esc closes the drawer.
- Tested in the page:
  - no console errors;
  - no horizontal scroll at 1024 and 1440 px;
  - delete + Undo restores the script and the idea (nothing was deleted);
  - the drawer and Esc work;
  - a trend goes into the Direction;
  - the Alternatives tabs work;
  - Edit text toggles;
  - B is ignored inside inputs;
  - toast + tab title "(1 ready)" appear with a simulated queue, and clicking the toast opens the script.
- Screenshots: `docs/layout-1024.png` and `docs/layout-1440.png`.

## Commits
Sections 1+2 and 3+4 were each committed together (they touched the same code); every other section has its own commit.

# Dark sus, invisible gate, taste: report (9 Dec 2026)

One commit per section (1 to 9), plus fixes found while testing. Before starting I backed up the data folder to
`../script-factory-data-backup-20261209/` (the previous round's backups `…-20261208d` etc. are still there).
No saved script, rule, pinned idea or trend setting was deleted. Moved and changed data is listed under "Data you should know about".

## 1. Sus is always dark / extreme
- The writer's sus rules, the brainstorm's sus rules and the 5 style examples now ask for the darkest possible line out of
  context (someone gone, buried, "won't wake up", hiding evidence), said deadpan by an adult. They also ask for creepy staging,
  each escalation darker than the last, and a re-sus darker than the hook. The reveal stays 100% innocent (hindsight check).
- Hard limits are in the writer, the brainstorm and the critic (`limits` → rejected), plus two checks:
  - a code check for things a kid could copy or harm being shown (kid in a trunk/fridge/dryer/oven, roofs, fire, knives,
    guns, self-harm words);
  - a model check for everything else.
- New checks: "sus lines are DARK out of context (not just odd)", "re-sus darker than the hook" (part of the re-sus row) and
  "hard limits".
- The brainstorm critic now scores how DARK the sus line is. Below 4 → rejected ("nobody can know I still do this" is a 2).
- Style example 5 (goat in a car trunk) tripped the new trunk rule itself, so I replaced it with a Roblox chat-bubble time-capsule
  example. Every example scene now has an FOV line.

## 2. Checks are invisible, all or nothing
- The scan window, every ✅/❌ badge and the inline scan line are gone. Writing shows "Writing…", a progress bar, the elapsed
  time and cancel. Cancel really stops the server job at its next model call; nothing half-done is saved.
- The pipeline is 3 versions → tournament → all checks → up to 3 repair rounds. Every repair now gets:
  - the failed checks;
  - the list of checks that pass and must keep passing;
  - the timing rule (add words → lengthen the scene and shift the later ones).
  Each round re-runs all checks. A repair that makes things worse is thrown away: the next round repairs the best version so far.
  This addresses the "dialogue fits its scene turned red after repair 1" regression.
- Still red → a silent fresh attempt (3 new versions), at most 2 extra attempts. Still red → nothing saved, and the page shows
  one line: "Couldn't make a good script from this idea — try another one." The details go to `data/logs/gate.log` and
  `data/failed/` only.
- "Change something" goes through the same gate. If it can't pass, the old version stays and the page says "Couldn't apply that
  change cleanly."
- Manual edits autosave without any check.
- The 7 pre-gate scripts moved to `data/archive/`, not deleted. The brainstorm's no-repeat check still reads that folder.

## 3. Idea list: max 10, simple cards
- `/api/ideas?mode=…` returns only that mode: pinned first, then newest, max 10 (pinned count toward the 10). Older unpinned
  ideas leave `ideas.json` but stay in `idea_history.json` for the no-repeat check. An idea that becomes a script is removed.
- A card shows only:
  - the title;
  - the new short "situation" field (max ~15 words);
  - the sus line as `🤫 Dad: “…”`, or, in normal mode, the new non-spoiling "hint" field.
  Pin and dismiss show on hover. Clicking fills in everything: title, premise, sus line with who and where, escalation,
  reveal, re-sus and Noncha's role.
- Sus titles must be "POV: [who] says/whispers/texts… '…'" or "POV: you hear '…'". The title-shape rotation is off in sus mode.
  `verify_ideas.py` no longer counts a repeated title shape as a failure in sus batches.

## 4. Loop ending
The checkbox is gone. The writer always gets the loop rule ("whenever it fits; sus: after the re-sus line") and writes
` Loop: yes` or ` Loop: no` in the overview. The loop check only runs when the script says `Loop: yes`.

## 5. Script fixes
- New check: every scene has an `FOV:` line. The layout rules now say so too.
- New model check: the re-sus payoff is visible on screen, not only spoken.
- New model check: the reveal's details match the setup (counts, names, objects).

## 6. Learning your taste
- 👍/👎 next to Copy on every script; clicking again removes the vote.
- ✕ on an idea shows reason chips: not sus enough / boring / seen it / unsafe / doesn't make sense / other.
- Everything goes to `data/reactions.json`. The last 30 reactions go into the brainstorm prompt and the critic as a
  LIKES / HATES list; the critic is told to reject ideas like the hated ones.
- Tested in the page: I voted 👍 and took it back (no vote stays). I dismissed "POV: you catch Mom whispering 'nobody can know I
  still do this'" with "not sus enough", the example you called too mild. That is now your first "hate".

## 7. Real timing
"Dialogue fits its scene" measures every line with the same local macOS voices, at the same rate, as "Preview with voices".
Results are cached per voice + line in `data/tts_cache.json`, and the check falls back to 2.5 words/s if `say` fails.
It is stricter than the estimate: a 6-word line takes about 3.2 s with the preview voices (the estimate said 2.4 s).
In the test it was the most common reason for a repair.

## 8. Scripts ready in advance
- After a brainstorm, the top 3 ideas (by the critic's rank) go into a background queue. The queue writes one script at a time
  through the full gate; a saved script marks its card "script ready". Clicking that card opens the script and removes the card.
- "Make 5 scripts" (under Brainstorm) runs unattended: it brainstorms if there are fewer than 5 fresh ideas, queues 5, and shows
  progress and then the results (title links, or "couldn't be made") under the button.
- The queue lives in memory: restarting the server forgets scripts that are still waiting. Scripts already saved are kept.

## 9. Comment bait
- Checked: the description ends with a question viewers want to answer, then one emoji and the hashtags.
- Every script gets a suggested pinned comment in its extras, shown under the script with a Copy button.

## Tests

### Two sus brainstorms
Both run live through the page's API (prewrite 3 for the first, 0 for the second). After each, `/api/ideas?mode=sus` returned
exactly 10 cards, and a card shows only the title, the situation and the `🤫 who: “line”` row (checked in the page).

| # | time | ideas kept | sus lines (who: line) |
|---|---|---|---|
| 1 | 681 s | 4 of 8 | Mom: "He finally stopped moving. Cover him up." · Mom (store): "He's never leaving this room again." · Mom: "Keep him under till the fizzing stops." · Mom (bubble): "Nobody will notice he's gone till Monday." |
| 2 | 561 s | 8 of 8 | Dad (chat): "Deleting Noncha at midnight. Nobody tell him." · Dad: "Hold still, I'll get him in one go." · Mom: "I need your brother silent by Friday." · Dad (chat): "Tie him down, he keeps running off" · Mom: "Nobody saw me bury the queen" · delivery guy: "Sign here for the head, please." · Mom (note): "Bury him before the frost, nobody finds out" · Big Sister: "Don't open the cooler. He stopped moving." |

All 12 are dark out of context: gone, buried, stopped moving, deleted, silenced. All are said, not shown, and stay within the
hard limits. Two are borderline (see "Decisions"). Brainstorm 1 kept only 4: the dark/guessable critic rejected the rest.
Both brainstorms are far too slow (9-11 min).

### Three sus scripts (no scan UI, only passing scripts saved)
| idea | result | attempts | time | FOV every scene | re-sus darker than hook and on screen |
|---|---|---|---|---|---|
| "nobody will notice he's gone till Monday" (snail) | saved 20261209-182149, 34/34 | 2 | 372 s | yes | the check said yes; I disagree: "Your turn next weekend" + Noncha's name on the snail rota is not darker than the hook |
| "he's never leaving this room again" (shopping cart) | saved 20261209-182555, 34/34 | 1 | 246 s | yes | yes, a line of carts rolls in, "Oh good, you're next." |
| "he finally stopped moving" (robot vacuum) | not saved, one-line message | 3 | 766 s | – | – |
| "hold still, I'll get him in one go" (spider) | not saved, one-line message | 3 | 687 s | – | – |
| "don't open the cooler" (sandwich) | crashed after 420 s: one CLI call failed (sign-in warning only), and the job ended with an error instead of a retry | 1 | 420 s | – | – |

Only passing scripts were saved (2 of 5). The failures were mostly the measured timing and the "not guessable from the first half" guess.
Problems this test showed:
- The cart script has Mom say "He screams when I touch him" and "Nobody can hear him scream." That is pain/torture wording, not "dark"
  in the way you want. The checks passed it.
- In both saved scripts Mom is in a place where she has no reason to be (store manager, a classroom after school).
- Both saved scripts use "Nobody…" in the hook, a sunglasses-slip reaction and a hero-style "acts" beat.
- Both saved scripts had a description question and a pinned comment.

### Forced failure
A test server on port 7791 (temp data folder, fake model that always writes a broken script; your data untouched).
I clicked Write script: the progress bar ran, all 3 attempts stayed red (3 files in the temp `failed/`, 3 lines in its
`gate.log`), the temp `scripts/` folder stayed empty, and the page showed exactly one line:
"Couldn't make a good script from this idea — try another one." No scan window exists in the page any more.

### Brookhaven
`grep -i brookhaven` over data/scripts, ideas.json, extras and variants: no hits.

## Data you should know about
- `data/archive/`: the 7 pre-gate scripts (moved, not deleted).
- `ideas.json`: older unpinned ideas beyond 10 per mode moved to the history (that is the new rule). Backup:
  `../script-factory-data-backup-20261209/`.
- `20261209-173550` ("Dad says 'he never stood a chance'") was saved by yesterday's gate before the FOV rule existed. It has no
  FOV lines. I left it in Saved scripts; archive it or redo it as you like.
- New files: `data/reactions.json`, `data/tts_cache.json`, `data/logs/gate.log`.

## Decisions you should review
- **Brainstorm size:** the dark + guessable + hard-limit critic is strict. Brainstorm 1 picked only 4 ideas after 5 passes;
  brainstorm 2 picked 8. I did not loosen the critic.
- **Sus batches and Roblox-native ideas:** only 3 sus formats are Roblox-native, so a sus batch can miss the
  "2 Roblox-native ideas" quota (verify_ideas reports it).
- **Some dark lines are borderline:** for example "Sharpen the knife by 11" in an escalation line (said, not shown) and an
  inflatable Santa head "on the roof" passed the critic. The script gate's hard-limit check would flag the roof or the knife if
  they reached a script.
- **Time per script:** writing one takes 4-13 minutes, and 3 of 5 ideas failed. That is too slow and too strict for daily use.

# Follow-up fixes: report (8 Dec 2026, evening)

One commit per section (0 to 6), then three fix commits found by the tests (prop clash, pause detection, list badge timing) and this report. Backups made before section 0:
`../script-factory-data-backup-20261208b/` (data folder). The SFX folder backup in that step failed (wrong folder name, `sfx`
instead of `sfx_library`), see section 6: the three sounds that were replaced are still in the earlier backup
`../script-factory-sfx-backup-20261208/meme/`. No saved script, rule, pinned idea or trend setting was changed.

## 0. The map is always Brookhaven (implied)
- `script_check.MAP_RULE` goes into the writer prompt, the change prompt, the repair prompt and the brainstorm prompt:
  never write "Brookhaven"; the Setting only describes the place inside the map.
- `script_check.strip_map()` removes it from generated text ("Brookhaven house bedroom" → "house bedroom"): every draft,
  change and repair, and every brainstorm field.
- Check 14 in the gate (`no_map`). "Brookhaven" is never shown or used as a trend.
- The two example files had "Setting: Brookhaven house bedroom"; fixed (they are no longer sent to the writer anyway, see 3).
- The 3 older saved scripts that mention it were left as they are (your data); their badge shows it as a red check.

## 1. Week tab removed
Nav button, view, JS, the `PUT /api/scripts/:id/status` endpoint and the posted/link fields are gone. `data/calendar.json`
stays on disk, unused. The written / rendered badges in Saved scripts stay.

## 2. Quality gate (all green or no script)
**Pipeline** (Write script and Change): draft → deterministic tidy (strip the map name, unknown/flagged sound ids → closest
usable sound, "Video length" = end of the last scene) → all checks → if anything is red, the failed checks with their exact
details go back to the model ("fix ONLY these") → up to 3 repair rounds → all green: saved and shown; still red: nothing is
saved (Write) or the old version stays (Change), the scan window shows what failed with a **Try again** button. The red
draft is kept in `data/failed/<time>.json` for debugging only (never in Saved scripts).

**Checks**: one list, `CHECKS` in `script_check.py` (id, group, name, kind). The scan window, the list badge, the repair
prompt and this table all read it. To add a check: add a row there and a function in `code_checks()` (kind "code") or a key in
the judge's JSON (kind "model", `JUDGE_PROMPT` in `server.py`).

| # | Group | Check | How (`id`) |
|---|---|---|---|
| 1 | Format & rules | Title: “POV:”, one emoji + hashtags, ≤ 100 chars | code (`title`) |
| 2 | Format & rules | Description: no “POV:”, one emoji + hashtags | code (`description`) |
| 3 | Format & rules | Total length ≤ 30 s | code (`length`) |
| 4 | Format & rules | Scenes back to back (no gaps or overlaps) | code (`contiguous`) |
| 5 | Format & rules | 4 to 8 scenes | code (`scene_count`) |
| 6 | Format & rules | Scene 1 starts at 0.0 s with dialogue + sound + movement | code (`hook`) |
| 7 | Format & rules | Every scene has a sound, a big one on the punchline | code (`scene_sounds`) |
| 8 | Format & rules | Sounds exist in the SFX library and are not flagged | code (`sound_ids`) |
| 9 | Format & rules | Audio track inside the video and matching the scene sounds | code (`audio_track`) |
| 10 | Characters & dialogue | Noncha + 1 to 3 other characters | code (`cast_size`) |
| 11 | Characters & dialogue | Speakers are in the Cast; cast matches the cast bible | code (`speakers`) |
| 12 | Characters & dialogue | Dialogue fits its scene (~2.5 words/s + pauses) | code (`dialogue_fit`) |
| 13 | Characters & dialogue | First line ≤ 6 words (hook) | code (`first_line`) |
| 14 | Content | Never mentions “Brookhaven” | code (`no_map`) |
| 15 | Content | No real brands or people; advertiser-friendly | code + model (`safe`) |
| 16 | Content | Follows the idea: premise and punchline are there | model (`follows_idea`) |
| 17 | Content | Structure follows the format's beat outline | code (`beats`) |
| 18 | Content | Not a structural copy of the last 10 scripts | code (`not_copy`) |
| 19 | Content | Joke check: clear punchline, a 12-year-old gets it, nothing explained after | model (`joke`) |
| 20 | Content | Loop ending: last shot matches the first shot's framing | code (`loop`) |

"Model" checks are one judge call per round (`JUDGE_PROMPT`): safe (also brands/people), follows the idea, joke (strict:
clear without explanation, a 12-year-old gets it first time, nothing explained after the punchline). The same call writes a
one-line premise and a payoff label for the script, which the brainstorm uses to avoid repeating it.
A check that does not apply is shown as "–" and not counted: loop ending when the box was not ticked, follows-the-idea and
beat outline for a free idea. So a script from an idea without loop is "✅ 19/19", with loop "✅ 20/20".

**Scan window**: opens while writing; one row per check with ⏳ / ✅ / ❌ / 🔧 and a one-line detail on red, the round
("repair round 2/3"), the history of the rounds, then a big green "All N checks passed" before the script is shown.
Every saved script keeps its last scan (`data/scans/<id>.json`); the list shows "✅ 19/19" or "❌ 2" and a click opens the scan.

**Manual edits**: autosave runs the code checks right away and shows the failing ones under the script; the badge turns red
with the number of failing checks. The model checks are NOT re-run on every autosave (one model call per keystroke pause
would be slow and costly): their last result is kept and marked "(before your edit)"; **Run full scan** in the scan window
re-runs them. Decision to review.

**Calibration**: the judge was tried on 2 saved scripts first (art teacher, badge/burger): both pass the model checks, so it
is not a blocker for normal scripts. The structural-copy check was calibrated on the 4 saved scripts: tree lot vs badge =
3 scene names and 5 scene sounds in order (red); every other pair ≤ 2 (green). Whoosh/pop/swish/tick/bed sounds and generic
scene names ("Setup", "The Reveal", "Punchline") do not count.

## 3. No fixed skeleton
The cause: the writer prompt sent `example_sus.md` (the remote story: "Something's Off" / meme_huh_cat → "Innocent
Explanation" / sfx_sparkle_1, "smiles way too wide" → red-light close-up / sfx_sting_1 → "Half Believing" / sfx_drip_1 →
reveal / meme_vine_boom) AND `SUS_RULES` listed the same 7 steps as a recipe. In sus mode that recipe overrode the idea's
format, so the badge idea came out as the tree-lot script.
- The writer now gets `layout_template.md`: the layout with placeholders only, no story, no scene names, no sounds.
- `SUS_RULES` keeps tone and kid-safety only ("follow the STRUCTURE of the idea's format, not a fixed recipe").
- Every format in `idea_formats.json` has its own `beats` (4-5 beats, last one `punchline`), passed to the writer as
  "STRUCTURE"; every scene gets a ` Beat: <id>` line. Check 17 verifies all beats are there in order; check 18 compares scene
  names and sound order with the last 10 saved scripts.
- `example.md` / `example_sus.md` stay in the folder for reference but are no longer used.

## 4. Brainstorm repetition
- **Rotation**: formats of the previous 2 batches are now hard-blocked (before: only the previous batch was blocked, and before that
  fix server_empty showed up in two batches in a row: 4cb0b7 and 767995). `verify_ideas.py` checks 2 batches back.
- **Payoff labels**: the old global "mechanic" list is replaced by 3-4 payoff labels per format (128 in total, all different),
  e.g. lag: "things pile onto the frozen player" / "the lag snaps everyone into a silly pose" / "the lag accidentally saves him" /
  "the big moment happens while he's frozen". The model writes the punchline first, then a free 3-6 word `payoff` and one
  label of the chosen format; code rejects a label that does not belong to the format.
- **Payoff dedupe**: a label used in the last 5 batches (or by a script's idea) is blocked; the payoff text and punchline are
  compared (word overlap) with the last 5 batches and the saved scripts' payoffs. The two lag ideas would now share
  "things pile onto the frozen player", the two badge ideas "a badge exposes someone's lie": the second one is rejected.
- **Props**: lowercase + plural strip only ("christmas tree", "ceiling fan", "pudding cup", "boarding pass" stay whole).
  Old history entries keep their old stems (cannot be recovered; they still work for overlap).
- **Saved scripts**: their premise (from the scan judge, the idea, or description + setting) and payoff are in the dedupe;
  a new code check blocks an idea with the same main character and the same key word as a saved script title (Little Brother +
  "secret" now blocks "trade a secret for dessert"); the ranker also gets the saved scripts and recent ideas and must name a
  `same_as` when an idea is the same situation in other words. Cast personalities are traits now (no "can't keep a secret",
  no "overconfident at grilling", no "always has a weird plan"); you have no `data/cast.md`, so `cast.default.md` was edited.
- **Sus vs normal**: 10 new sus-only formats (overheard out of context, caught mid-act, scary shadow, too quiet, message
  preview, suspiciously nice, secret room, who did it, knock at night, weird request), each sus-capable format has a "Sus:" line,
  sus mode uses only those (32 formats; time skip stays, callback loop / copycat / escalation etc. are pov-only now), every sus
  idea must have a `sus_beat`, and the ranker scores "sus" 1-5 (below 3 = rejected). The old code borrowed pov formats in sus
  mode when sus ones ran short; removed. Normal POV: 29 comedy formats (Roblox ones in both).
- **Batch 1c541a (2 ideas)**: the cause was the old critic: 27 of its candidates were rejected because the critique sentence
  contained a reject word, and there were only 2 passes. Now: up to 5 passes until there are 8; the last pass relaxes only the
  soft filters (reject words in the critique sentence, title curiosity), never the hard rules; when a quota pass would leave
  the batch short, the dropped ideas go back in.
- Bug found on the way: the history stored `mode: null` for every idea (the mode sat under another key); fixed.

## 5. Idea cards and titles
- One indicator: ★ to ★★★ from the rank normalised within its batch (top third ★★★); old ideas use their 1-10 score; nothing
  when there is neither.
- The ranker now answers `title_spoils` and `title_clear` (1-5) with your three examples in the prompt; a spoiling title or
  `title_clear` < 4 is rejected.

## 6. Small fixes
- `input[type=checkbox] { width:auto; flex:none; padding:0 }`: "loop ending" sits inline next to Write script again.
- "Flagged" (meme sound < 0.4 s or > 5 s) is decided once on the server (`script_check.flagged`); the SFX page, the writer's
  sound list and check 8 use it. Before a scan, a flagged id is swapped for the closest usable sound.

**Search again** (up to 3 next results each; keep only 0.4-5 s; the original restored byte-identical otherwise):

| Sound | Before | Tried | Result |
|---|---|---|---|
| meme_huh_cat | 0.30 s | #1: 5.795 s; #2: 2.016 s | kept result 2 (2.02 s) |
| meme_oof | 0.35 s | #2: 0.262 s; #3: 0.37 s; #4: 0.845 s | kept result 4 (0.84 s) |
| meme_discord_notification | 0.33 s | #1: 18.458 s; #2: 0.33 s; #3: 0.33 s | no result in 0.4-5 s: original restored (stays flagged, excluded from the writer) |
| meme_pop | 0.24 s | #1: 0.141 s; #2: 0.29 s; #3: 1.323 s | kept result 3 (1.32 s) |

Listen to the three new ones before using them: huh_cat is now a "confused cross-eyed kitten" meme (2.0 s), oof is a Minecraft-style "oof" (0.85 s), pop an anime pop (1.3 s). The originals are in `../script-factory-sfx-backup-20261208/meme/`. meme_discord_notification stays flagged and is never offered to the writer.

## Tests

### Brainstorms (sus, then pov)
Sus: 8 ideas in 181 s (2 passes). Pov, first try: **7 ideas** in 404 s (5 passes). Cause: the prop check called two
different compound props the same when they shared the last word ("sleeping bag" ~ "takeout bag", "cocoa cup" ~ "pudding cup",
"shopping cart" ~ "luggage cart"); 20 candidates died on that. Fixed (they now only clash when equal, or when one is a single
word that is the other's head noun, e.g. "paint" ~ "blue paint"), and the last top-up pass now relaxes the recent-props filter.
Pov again: 8 ideas in 244 s (2 passes). That 7-idea batch stays in the history; the table shows the sus batch and the second pov batch.

| Run | Title | Format (🟥 Roblox) | Mechanic (payoff type) | Payoff | Trend | Setting | ★ |
|---|---|---|---|---|---|---|---|
| sus | POV: you're the only one who sees the sunflower staring 🌻 | Nobody believes me | Noncha turns out to be the cause | flower follows his sunglasses' glare | Plants vs Brainrots (game) | plants vs brainrots | ★★ |
| sus | POV: it's midnight and the tent grows claws ⛺ | Scary shadow | the scary shape is something tiny | tiny moth on the flashlight lens | – | camping trip | ★★★ |
| sus | POV: Mom says he has to go tonight 👂 | Overheard out of context | the full sentence is harmless and dumb | giant inflatable reindeer fills garage | – | living room | ★★★ |
| sus | POV: Dad tries to bury a shoebox at dawn 🌳 | Caught mid-act | the real reason is dumb | Photos of Dad's mullet | – | park | ★★★ |
| sus | POV: the controller vanished and nobody is blinking 🎮 | Who did it | the culprit is the least likely one | Vacuum docks with stolen controller | – | gaming setup | ★★ |
| sus | POV: you think nobody saw your 6-7 in the elevator 🛗 | Emote at the wrong time 🟥 | the emote spreads to everyone | Dad's cucumber eyes copy the wobble | 6-7 (slang) | hotel | ★★★ |
| sus | POV: you respawn and the barn is full of eyes 👀 | Respawn 🟥 | respawning somewhere ridiculous | hens in party glasses | – | farm | ★★★ |
| sus | POV: you and your big sister trade for a mystery egg 🥚 | Trade gone wrong 🟥 | the trade is a trick | chick holds dishes coupon | – | mall | ★★ |
| pov | POV: you think nobody can find you in the library 📚 | Camera / first person glitch 🟥 | first person reveals Noncha's own mess | box labeled NONCHA with arrows | – | library | ★★★ |
| pov | POV: you said 'I never play on school nights' 📅 | Badge pop-up 🟥 | a badge reveals Noncha's embarrassing stat | streak banner drops over Noncha | – | classroom | ★★★ |
| pov | POV: you and your dad copy each other at drop-off 🎒 | Copycat | the copy does it worse and gets the credit | kids cheer for dragged Dad | 6-7 (slang) | car | ★★★ |
| pov | POV: your best friend won't stop crunching at the sleepover 🥔 | The narrator is the problem | the camera shows Noncha's own habit | chip bags pile under his blanket | – | living room | ★★★ |
| pov | POV: when the doctor says she'll be right back 🩺 | Time skip | the aftermath is bigger than the setup | waiting room became tiny town | – | doctor's office | ★★ |
| pov | POV: nobody told you Mom is a pro miner ⛏️ | Unexpected expert | the expert does it without looking | Mom surfaces wearing golden crown | Depth Incremental (game) | depth incremental | ★★★ |
| pov | POV: the deli counter wants you to take a number 🎟️ | Literal interpretation | the instruction is followed perfectly and ruins it | whole store queues behind Noncha | – | supermarket | ★★ |
| pov | POV: it's dinner and one broccoli is hiding 🥦 | Escalation | each fix makes it bigger | tablecloth lifts, broccoli mountain | – | dinner table | ★★ |

`python3 verify_ideas.py 3` on these batches: every rule passes (format and title shape unique, no format from the 2 batches
before, payoff types belong to the format and are not repeated from the last 5 batches, no payoff/punchline overlap with
earlier ideas or saved scripts, ≥ 2 Roblox-native, 2-3 trends with a game as the setting, every sus idea has a sus moment and a
sus format), except "batch 2: 7 ideas", the pov run before the fix. "Brookhaven" appears 0 times in `data/ideas.json`.

### Three scripts from ideas with different formats
First attempt: the first script ("Mom says he has to go tonight") stayed red after 3 repair rounds, so it was correctly **not
saved**, but the reason was a bug in the checker: the new " Beat:" line under "Time: 0.0-2.0s" was read as "2 seconds of beat",
a pause, so every scene seemed too short and kept getting longer. Fixed (a pause is never read across a line break), the run
stopped, and all three written again:

```
### POV: Mom says he has to go tonight 👂  [out_of_context, loop=False]  saved=True sid=20261208-210233 68s
- Draft: 17/19 · red: audio_track: scene 2: sfx_creak_1 has no cue between 2 and 4s | dialogue_fit: Scene 3: 6 words need ~2.4s but the scene is 2.0s (max ~5 words)
- Repair round 1: 19/19

### POV: the deli counter wants you to take a number 🎟️  [literal, loop=False]  saved=True sid=20261208-210343 72s
- Draft: 18/19 · red: audio_track: scene 2: sfx_tick_1 has no cue between 3 and 7s
- Repair round 1: 19/19

### POV: you said 'I never play on school nights' 📅  [badge_popup, loop=True]  saved=True sid=20261208-210433 48s
- Draft: 20/20
```
All three: 19/19 (no loop) and 20/20 (with loop ending) on the final round; each has a Beat line per scene. Model calls:
3 drafts + 5 judge calls + 2 repairs.

Scene names and sound order next to the tree-lot script:

| Script | Scenes (sounds) | vs tree lot: same names / same sounds in order |
|---|---|---|
| tree lot 20261208-153222 | Closing Time (sfx_whoosh_1) → Something's Off (meme_huh_cat) → Innocent Explanation (sfx_sparkle_1) → Don't Look (sfx_sting_1) → Half Believing (sfx_drip_1) → The Reveal (meme_vine_boom) → Noncha's Face (sfx_heartbeat_1) | – |
| POV: Mom says he has to go tonight 👂 (20261208-210233) | Wrong Door To Walk Past (sfx_footsteps_1, sfx_creak_1) → Dad Makes It Worse (sfx_creak_1, meme_huh_cat) → Noncha Imagines Everything (sfx_heartbeat_1, sfx_riser_1) → One More Word (sfx_creak_1, sfx_sting_1) → The Rescue (sfx_door_1, sfx_whoosh_1) → Help Me Deflate Him (meme_vine_boom, sfx_pop_1) | 0 / 1 |
| POV: the deli counter wants you to take a number 🎟️ (20261208-210343) | Next Customer (sfx_bed_chatter, sfx_pop_1) → Taking It (sfx_swish_1, sfx_tick_1) → The Whole Number (sfx_creak_1, sfx_hit_big_1) → Coming Through (sfx_footsteps_1, sfx_whoosh_2) → Follow the One (sfx_footsteps_1, meme_huh_cat) → Number One (meme_vine_boom, meme_crowd_laugh) | 0 / 0 |
| POV: you said 'I never play on school nights' 📅 (20261208-210433) | Roll Call (sfx_bed_chatter) → Hand Up (sfx_swish_1) → Early Bedtime (sfx_creak_1) → Suspicious Glow (meme_huh_cat) → Ping (meme_ding) → Something Above (sfx_riser_1) → Four Hundred Days (sfx_hit_big_1, meme_vine_boom, sfx_bed_chatter) | 0 / 1 |

None shares a scene name with the tree-lot script; at most 1 scene sound in the same order (the limit is 2). The badge script
(the one that used to copy the tree lot) now follows the badge beat outline: action → hiding → badge → punchline.

### Forced failure
On "the deli counter wants you to take a number" (one of the test scripts) in the page: "Brookhaven" added to the Setting and
Scene 2's line made 16 words. After the autosave the badge went from "✅ 19/19" to "❌ 2" (list and editor), and the scan
window shows both in red:
- Dialogue fits its scene: "Scene 2: 16 words need ~6.4s but the scene is 4.0s (max ~10 words)"
- Never mentions "Brookhaven": "“Brookhaven” appears 1×: “Setting: Brookhaven supermarket deli counter”"
The model rows say "(before your edit)". The text was then put back (byte-identical to before, checked with diff) and it is
19/19 again. Found on the way: the list could show the badge of the moment before the scan finished; fixed.

### Brookhaven
0 times in the 3 new scripts and in the 23 new ideas (and in all of `data/ideas.json`).

## Decisions you should review
- Model checks do not re-run on every autosave (marked "(before your edit)"; **Run full scan** re-runs them).
- Not-applicable checks are left out of the count (19/19 without loop, 20/20 with loop).
- The judge was calibrated to be fair, not harsh: it passed all scripts so far. If you want it stricter, the wording is in
  `JUDGE_PROMPT` in `server.py`.
- The three sounds that came back from "search again" are different recordings (see the SFX table); listen before using them.
- `example.md` / `example_sus.md` are unused now; delete them if you like.
- Old history ideas keep their old prop stems and old mechanic labels; the verifier flags those old batches (that is the "before").



---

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

