"""Independent check of the last N brainstorm batches (default 3) against every brainstorm rule.

    python3 verify_ideas.py [N]

Rereads data/ideas.json, data/idea_history.json and the saved scripts, reclassifies every title itself and prints a
markdown table plus PASS/FAIL per rule. Exit code 1 when a rule fails.
"""
import itertools
import json
import re
import sys
from pathlib import Path

import brainstorm as b

APP = Path(__file__).resolve().parent
n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
cat = b.catalog()
ideas = json.loads((APP / "data" / "ideas.json").read_text())
batches = []
for it in sorted((i for i in ideas if i.get("batch")), key=lambda i: i["created"]):
    if not batches or batches[-1][0] != it["batch"]:
        batches.append((it["batch"], []))
    batches[-1][1].append(it)
batches = batches[-n:]
first = min(i["created"] for _, items in batches for i in items)
ours = {i["id"] for _, items in batches for i in items}
before = [h for h in b.history() if h.get("id") not in ours and (h.get("shown") or 0) < first]
meta = json.loads((APP / "data" / "script_meta.json").read_text()) if (APP / "data" / "script_meta.json").exists() else {}
from_ideas = {m.get("idea_id") for m in meta.values()}
titles_from_ideas = {i["title"] for i in ideas if i["id"] in from_ideas} | {h.get("title") for h in b.history() if h.get("id") in from_ideas}
# a script written from one of these ideas is that idea, not a duplicate of it
scripts = [s for s in b.script_entries([APP / "data" / "scripts", APP / "data" / "trash"]) if s["title"] not in titles_from_ideas]
trends = json.loads((APP / "data" / "trends.json").read_text())["items"]

hb = [items for _, items in b.batches(b.history()) if not {i.get("id") for i in items} & ours]
fmts = {f["id"]: f for f in cat["formats"]}
fails = []
print("| # | batch | title | format | mechanic (payoff type) | payoff | trend | setting | ★ |\n|---|---|---|---|---|---|---|---|---|")
k = 0
for bi, (bid, items) in enumerate(batches, 1):
    for it in items:
        k += 1
        pat = b.pattern_of(it["title"], cat)["id"]
        it["_pat"], it["_den"] = pat, b.is_denial(it["title"])
        tr = f"{it['trend']} ({it.get('trend_type', '')})" if it.get("trend") else "–"
        stars = "★" * (1 + (it.get("rank_of", 1) > 1) * round(2 * (1 - (it.get("rank", 1) - 1) / max(1, it.get("rank_of", 1) - 1)))) if it.get("rank") else "?"
        print(f"| {k} | {bi} {it.get('format', '')} | {it['title']} | {it.get('fmt_name', '?')}{' 🟥' if it.get('family') == 'roblox' else ''} | "
              f"{it.get('mechanic', '?')} | {it.get('payoff') or '–'} | {tr} | {it.get('setting', '')} | {stars} |")
        f = fmts.get(it.get("fmt"), {})
        if it.get("mechanic") not in f.get("mechanics", []):
            fails.append(f"payoff type “{it.get('mechanic')}” does not belong to {it.get('fmt')}: {it['title']}")
        if it.get("format") == "sus" and (len(it.get("sus_beat") or "") < 8 or "sus" not in f.get("modes", [])):
            fails.append(f"sus batch idea without a sus moment or with a non-sus format: {it['title']}")
        if re.search(r"brookhaven", json.dumps(it, ensure_ascii=False), re.I):
            fails.append(f"mentions Brookhaven: {it['title']}")
        if b.REJECT_WORDS.search(it.get("critique") or ""):
            fails.append(f"critique with a reject word: {it['title']}")
    fm = [i.get("fmt") for i in items]
    pt = [i["_pat"] for i in items]
    if len(set(fm)) != len(fm):
        fails.append(f"batch {bi}: a format is repeated")
    if len(set(pt)) != len(pt) and items[0].get("format") != "sus":  # sus titles share one natural form
        fails.append(f"batch {bi}: a title pattern is repeated: {sorted(p for p in pt if pt.count(p) > 1)}")
    if sum(i["_den"] for i in items) > 1:
        fails.append(f"batch {bi}: more than one quoted-denial title")
    tr = [i["trend"] for i in items if i.get("trend")]
    if len(set(tr)) != len(tr):
        fails.append(f"batch {bi}: a trend is used twice")
    if not 2 <= len(tr) <= 3:
        fails.append(f"batch {bi}: {len(tr)} trend ideas (should be 2-3)")
    if not any(i.get("trend_type") == "game" and i.get("setting") == i["trend"].lower() for i in items if i.get("trend")):
        fails.append(f"batch {bi}: no trending game used as the setting")
    if sum(1 for i in items if i.get("family") == "roblox") < 2:
        fails.append(f"batch {bi}: fewer than 2 Roblox-native ideas")
    st = [i.get("setting") for i in items]
    if len(set(st)) != len(st):
        fails.append(f"batch {bi}: a setting is repeated")
    if len(items) != b.BATCH:
        fails.append(f"batch {bi}: {len(items)} ideas (should be {b.BATCH})")
    before2 = ([x for _, it2 in batches[max(0, bi - 3):bi - 1] for x in it2] +
               [x for it2 in hb[len(hb) - max(0, 3 - bi):] for x in it2] if bi < 3 else [x for _, it2 in batches[bi - 3:bi - 1] for x in it2])
    again = sorted({i.get("fmt") for i in items} & {i.get("fmt") or i.get("format") for i in before2})
    if again:
        fails.append(f"batch {bi}: formats also in the 2 batches before: {again}")
    for i in items:
        if len(b.strip_emoji(i["title"])) > b.TITLE_MAX:
            fails.append(f"too long: {i['title']}")
        for t in trends:
            if re.search(rf"(?<![a-z0-9]){re.escape(t['name'].lower())}(?![a-z0-9])[^.!?]{{0,20}}\b{b.SPEAK_VERBS}\b",
                         f"{i['title']} {i.get('premise', '')}".lower()):
                fails.append(f"trend as speaker: {i['title']}")

allc = [dict(i, format=i.get("fmt")) for _, items in batches for i in items]
recent = [x for it2 in hb[-b.PAYOFF_BATCHES:] for x in it2]
for a in allc:
    for h in recent + [x for x in scripts if x.get("payoff")]:
        r = b.same_payoff(a, h)
        if r:
            fails.append(f"payoff like an earlier one: {a['title']} ~ {h.get('title')} ({r})")
        if a.get("mechanic") and a.get("mechanic") == h.get("mechanic"):
            fails.append(f"payoff type repeated from the last {b.PAYOFF_BATCHES} batches: {a['mechanic']} ({a['title']} / {h.get('title')})")
for a, c in itertools.combinations(allc, 2):
    if a.get("mechanic") and a.get("mechanic") == c.get("mechanic"):
        fails.append(f"mechanic repeated: {a['mechanic']} ({a['title']} / {c['title']})")
    r = b.props_overlap(set(a.get("props") or []), set(c.get("props") or []))
    if r:
        fails.append(f"prop repeated: {r} ({a['title']} / {c['title']})")
    r = b.same_payoff(a, c)
    if r:
        fails.append(f"same payoff: {a['title']} / {c['title']} ({r})")
for a, c in itertools.combinations(allc, 2):
    r = b.too_similar(a, c, cat)
    if r:
        fails.append(f"near-duplicate across batches: {a['title']} ~ {r}")
for a in allc:
    for h in before:
        r = b.too_similar(a, h, cat, dismissed=bool(h.get("dismissed")))
        if r:
            fails.append(f"like an earlier idea: {a['title']} ~ {r}")
    for s in scripts:
        r = b.too_similar(a, s, cat)
        if r:
            fails.append(f"like a saved script: {a['title']} ~ {r}")

print(f"\nbatches: {[len(items) for _, items in batches]}, earlier ideas checked: {len(before)}, saved scripts checked: {len(scripts)}")
print("PASS" if not fails else "FAIL\n- " + "\n- ".join(fails))
sys.exit(1 if fails else 0)
