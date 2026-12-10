#!/usr/bin/env python3
"""
sfx_import.py - bouwt je lokale meme-SFX-library voor de scriptfactory.

Gebruik:
    python sfx_import.py                      # leest meme_links.txt
    python sfx_import.py mijn_lijst.txt       # andere lijst
    python sfx_import.py --force              # alles opnieuw verwerken
    python sfx_import.py --studio             # eigen copyrightvrije SFX uit Noncha Studio toevoegen
    python sfx_import.py --seed               # fill the library from sfx_seed.json (fetches missing meme sounds)

Formaat van meme_links.txt (een regel per sound, # = commentaar):
    https://www.myinstants.com/en/instant/vine-boom-sound-70972/ | punchline,shock
    https://www.myinstants.com/media/sounds/bruh.mp3 | fail
    search: vine boom | punchline,shock                 <- zoekt op Myinstants, neemt het eerste resultaat
    C:/Downloads/fahh.mp3 | punchline | fahh            <- lokaal bestand + eigen naam
Kolommen: bron | tags (komma-gescheiden, optioneel) | naam (optioneel)

Wat het doet per sound:
  1. haalt de mp3 op (zoekterm, Myinstants-pagina, directe mp3-link of lokaal bestand)
  2. knipt stilte aan begin en eind weg
  3. trekt het volume gelijk (loudnorm, -14 LUFS)
  4. bewaart als sfx_library/meme/meme_<naam>.mp3
  5. werkt sfx_library/sfx_library.json bij (id, bestand, tags, duur, bron, resolved_url)

Nodig: Python 3.8+ en ffmpeg in je PATH. Geen extra Python-pakketten.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlparse

ROOT = Path(__file__).resolve().parent
LIB_DIR = ROOT / "sfx_library"
MEME_DIR = LIB_DIR / "meme"
MANIFEST = LIB_DIR / "sfx_library.json"
LINKS = ROOT / "meme_links.txt"
TARGET_LUFS = -14
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
SEARCH_URL = "https://www.myinstants.com/en/search/?name={q}"


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"-?\d{3,}$", "", text)          # myinstants-nummers achteraan weg
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    text = re.sub(r"_(sound|sound_effect|sfx|meme)$", "", text)
    return text or "sound"


def http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def search_results(term: str) -> list:
    """Myinstants-zoekresultaten (pagina-URL's) in volgorde, zonder dubbels."""
    html = http_get(SEARCH_URL.format(q=quote_plus(term))).decode("utf-8", errors="ignore")
    out = []
    for href in re.findall(r'href="(/[a-z]{2}/instant/[^"]+/)"', html):
        url = urljoin("https://www.myinstants.com", href)
        if url not in out:
            out.append(url)
    return out


def resolve_source(src: str, skip: int = 0):
    """Geeft (mp3_bytes_of_pad, voorgestelde_naam, resolved_url) terug.
    skip = hoeveel zoekresultaten overslaan (voor 'opnieuw zoeken')."""
    if src.lower().startswith("search:"):
        term = src.split(":", 1)[1].strip()
        results = search_results(term)
        if len(results) <= skip:
            raise ValueError(f"geen {'volgend ' if skip else ''}zoekresultaat voor '{term}'")
        data, _, url = resolve_source(results[skip])
        return data, slugify(term), url

    if not src.lower().startswith(("http://", "https://")):
        p = Path(src).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"lokaal bestand niet gevonden: {p}")
        return p, slugify(p.stem), str(p)

    if urlparse(src).path.lower().endswith(".mp3"):
        return http_get(src), slugify(Path(urlparse(src).path).stem), src

    # Myinstants-pagina: zoek de mp3-link in de HTML
    html = http_get(src).decode("utf-8", errors="ignore")
    m = re.search(r"""(/media/sounds/[^'"\s]+?\.mp3)""", html)
    if not m:
        raise ValueError("geen mp3 gevonden op deze pagina")
    mp3_url = urljoin(src, m.group(1))
    name = Path(urlparse(src).path.rstrip("/")).name or Path(m.group(1)).stem
    return http_get(mp3_url), slugify(name), src


def ffmpeg_process(in_path: Path, out_path: Path):
    silence = (
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,"
        "areverse,"
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
        "areverse"
    )
    filt = f"{silence},loudnorm=I={TARGET_LUFS}:TP=-1.0:LRA=11"
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-i", str(in_path), "-af", filt, "-ar", "44100", "-ac", "2",
           "-codec:a", "libmp3lame", "-q:a", "2", str(out_path)]
    subprocess.run(cmd, check=True)


def trim_silence(path: Path, threshold_db: int = -35):
    """Knipt stilte aan begin en eind strenger weg (in place). Voor sounds met een lange staart of aanloop."""
    filt = (f"silenceremove=start_periods=1:start_threshold={threshold_db}dB:start_silence=0.02,areverse,"
            f"silenceremove=start_periods=1:start_threshold={threshold_db}dB:start_silence=0.05,areverse")
    tmp = path.with_name(path.stem + ".trim" + path.suffix)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-af", filt,
                    "-ar", "44100", "-ac", "2", "-codec:a", "libmp3lame", "-q:a", "2", str(tmp)], check=True)
    if duration(tmp) < 0.05:  # alles weggeknipt: origineel houden
        tmp.unlink()
        raise ValueError("trimming would remove the whole sound")
    tmp.replace(path)


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True).stdout.strip()
    return round(float(out), 3)


def load_manifest() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {"version": 1, "sounds": []}


def save_manifest(manifest: dict):
    LIB_DIR.mkdir(parents=True, exist_ok=True)
    manifest["sounds"].sort(key=lambda s: s["id"])
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def parse_line(line: str):
    parts = [p.strip() for p in line.split("|")]
    src = parts[0]
    tags = [t.strip().lower() for t in parts[1].split(",") if t.strip()] if len(parts) > 1 and parts[1] else []
    name = slugify(parts[2]) if len(parts) > 2 and parts[2] else None
    return src, tags, name


def parse_lines(path: Path):
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        src, tags, name = parse_line(line)
        yield n, src, tags, name


def import_one(manifest: dict, src: str, tags: list, name=None, force=False, skip=0) -> tuple:
    """Verwerkt een sound en werkt de manifest (in het geheugen) bij. Geeft (status, entry) terug."""
    by_source = {s["source"]: s for s in manifest["sounds"]}
    used_ids = {s["id"] for s in manifest["sounds"]}
    existing = by_source.get(src)
    if existing and not force and (LIB_DIR / existing["file"]).exists():
        # tags/naam bijwerken mag altijd zonder opnieuw te downloaden
        if tags:
            existing["tags"] = sorted(set(["meme"] + tags))
        return "skipped", existing
    data, suggested, resolved = resolve_source(src, skip)
    base = name or suggested
    sid = f"meme_{base}"
    if existing:
        sid = existing["id"]
    else:
        i = 2
        while sid in used_ids:
            sid = f"meme_{base}_{i}"; i += 1
    MEME_DIR.mkdir(parents=True, exist_ok=True)
    out = MEME_DIR / f"{sid}.mp3"

    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.mp3"
        if isinstance(data, Path):
            shutil.copy(data, raw)
        else:
            raw.write_bytes(data)
        ffmpeg_process(raw, out)

    entry = {
        "id": sid,
        "file": out.relative_to(LIB_DIR).as_posix(),
        "category": "meme",
        "tags": sorted(set(["meme"] + (tags or (existing or {}).get("tags", [])))),
        "duration": duration(out),
        "source": src,
        "resolved_url": resolved,
        "search_index": skip,
        "risk": "meme",
    }
    if existing:
        existing.update(entry)
    else:
        manifest["sounds"].append(entry)
    return "ok", entry


STUDIO_SOUNDS = ROOT.parent / "noncha-studio" / "library" / "sounds.json"


def import_studio(manifest: dict) -> int:
    """Neemt de eigen (zelf gesynthetiseerde, copyrightvrije) SFX van Noncha Studio over als category 'sfx'."""
    own = LIB_DIR / "own"
    own.mkdir(parents=True, exist_ok=True)
    have = {s["source"] for s in manifest["sounds"]}
    n = 0
    for s in json.loads(STUDIO_SOUNDS.read_text()) if STUDIO_SOUNDS.exists() else []:
        if s.get("kind") != "sfx" or not s.get("safe"):
            continue
        src = Path(s["file"]).expanduser()
        if not src.exists() or str(src) in have:
            continue
        sid = "sfx_" + slugify(s.get("id", src.stem).replace("sfx-", ""))
        out = own / f"{sid}.mp3"
        ffmpeg_process(src, out)
        manifest["sounds"].append({"id": sid, "file": out.relative_to(LIB_DIR).as_posix(), "category": "sfx",
                                   "tags": sorted(set(s.get("tags", []))), "duration": duration(out),
                                   "source": str(src), "resolved_url": str(src), "search_index": 0, "risk": "own"})
        n += 1
    return n


SEED = ROOT / "sfx_seed.json"


def import_seed(lock=None) -> tuple:
    """Fills the library from sfx_seed.json (same ids, tags and pages as the original library).
    Own sounds come with the repo (sfx_library/own/); missing meme sounds are fetched again from their page.
    Returns (added, failed). Safe to run again: sounds that are already there are skipped."""
    import contextlib
    lock = lock or contextlib.nullcontext()
    seed = json.loads(SEED.read_text(encoding="utf-8"))["sounds"] if SEED.exists() else []
    added = failed = 0
    for s in seed:
        with lock:
            have = {x["id"]: x for x in load_manifest()["sounds"]}
        if s["id"] in have and (LIB_DIR / have[s["id"]]["file"]).exists():
            continue
        f = LIB_DIR / s["file"]
        try:
            if not f.exists():
                if s.get("category") != "meme":
                    raise FileNotFoundError(f"{s['file']} is missing (own sounds come with the repo)")
                data, _, _ = resolve_source(s["resolved_url"])
                f.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory() as tmp:
                    raw = Path(tmp) / "raw.mp3"
                    raw.write_bytes(data)
                    ffmpeg_process(raw, f)
            entry = dict(s, duration=duration(f))
            with lock:
                m = load_manifest()
                m["sounds"] = [x for x in m["sounds"] if x["id"] != s["id"]] + [entry]
                save_manifest(m)
            added += 1
            print(f"  OK   {s['id']}")
        except Exception as e:
            failed += 1
            print(f"  FAILED {s['id']}: {e}")
    return added, failed


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if "--seed" in sys.argv:
        if not shutil.which("ffmpeg"):
            sys.exit("ffmpeg not found. Install it (macOS: brew install ffmpeg) and try again.")
        ok, bad = import_seed()
        return print(f"Done: {ok} sounds added, {bad} failed ({len(load_manifest()['sounds'])} sounds in the library)")
    if "--studio" in sys.argv:
        m = load_manifest(); n = import_studio(m); save_manifest(m)
        return print(f"{n} eigen SFX uit Noncha Studio toegevoegd ({len(m['sounds'])} sounds totaal)")
    links_file = Path(args[0]) if args else LINKS
    if not links_file.exists():
        sys.exit(f"Lijst niet gevonden: {links_file}")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg niet gevonden. Installeer het en zet het in je PATH.")

    manifest = load_manifest()
    ok = skipped = failed = 0
    for n, src, tags, name in parse_lines(links_file):
        try:
            status, entry = import_one(manifest, src, tags, name, force)
            if status == "skipped":
                skipped += 1
                continue
            ok += 1
            print(f"  OK   {entry['id']:<35} {entry['duration']:>6.2f}s  {','.join(entry['tags'])}  <- {entry['resolved_url']}")
        except Exception as e:
            failed += 1
            print(f"  FOUT regel {n}: {src}\n       -> {e}")
        save_manifest(manifest)  # na elke sound, zodat een crash niets kwijtraakt

    save_manifest(manifest)
    print(f"\nKlaar: {ok} nieuw/bijgewerkt, {skipped} al aanwezig, {failed} mislukt.")
    print(f"Library: {MANIFEST}  ({len(manifest['sounds'])} sounds)")


if __name__ == "__main__":
    main()
