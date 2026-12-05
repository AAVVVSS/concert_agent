"""
Music tips: turn the saved Instagram collection "music tips" into Tidal playlists.

The run (see cloud/prompts/music_tips.md) goes through these steps. Claude does
the reading in between: captions, frames, covers and transcripts.

Main route: the built-in browser on Alfred's computer reads the collection with
cloud/browser/music_tips.js (text via Instagram's own API, media by looking at
screenshots), and `ingest` records the posts. Instagram refuses most requests
from cloud addresses, so the cookie route (`fetch`) is only a fallback.

    ingest   Record posts read by the browser route.
    fetch    New posts from the collection, slowly, with the session cookie.
             Media lands in cloud/runs/tmp/music_tips/<shortcode>/.
    prepare  Frames and a contact sheet per video, 3x3 crops on request,
             audio transcripts (faster-whisper, optional).
    crop     Split one image into an N x N grid (cover grids).
    search   Check Claude's guesses against Tidal; rank candidates and attach
             artist profiles, genre buckets and the account's genre history.
    apply    Add the chosen full albums to the private genre playlists
             ("Tips · <bucket>", then "… 2" past PLAYLIST_CAP tracks), learn
             the account profiles, write the run log and the phone message.

State lives in cloud/data/music_tips.json (seen posts, added albums,
playlists) and cloud/data/ig_accounts.json (per-account genre history and
optional seeds you write by hand). The Instagram cookie is read from
IG_SESSION_FILE in the project's private folder and is never printed.

Exit code 3 from `fetch` means Instagram refused the cookie (login needed,
challenge or rate limit). The run then switches to the browser fallback.

Usage:
    uv run python cloud/music_tips.py cookie <uploaded file> [--check]   # install the cookie
    uv run python cloud/music_tips.py seen                              # shortcodes done, for igFeed
    uv run python cloud/music_tips.py ingest browser_posts.json         # posts read by the browser route
    uv run python cloud/music_tips.py fetch [--limit 40]                # cookie route (often blocked from the cloud)
    uv run python cloud/music_tips.py prepare
    uv run python cloud/music_tips.py crop <image> [--grid 3]
    uv run python cloud/music_tips.py search cloud/runs/tmp/music_tips/guesses.json
    uv run python cloud/music_tips.py apply cloud/runs/tmp/music_tips/decisions.json [--dry-run]
"""

import argparse
import difflib
import json
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))

ROOT = Path(__file__).parent
STATE_FILE = ROOT / "data" / "music_tips.json"
ACCOUNTS_FILE = ROOT / "data" / "ig_accounts.json"
PROFILES_FILE = ROOT / "data" / "artist_profiles.json"
RUNS_DIR = ROOT / "runs"
WORK_DIR = RUNS_DIR / "tmp" / "music_tips"
IG_SESSION_FILE = Path(os.environ.get("IG_SESSION_FILE", "/mnt/project-files/instagram/session.json"))

COLLECTION_NAME = "music tips"
PLAYLIST_PREFIX = "Tips · "
# A big list post (a topster, a year-end list) gets its own playlist once Alfred says yes:
# decisions carry "list": "<name>" and its albums go to "Tips · List · <name>", not to a genre bucket.
LIST_PREFIX = "List · "
PLAYLIST_CAP = 120
DEFAULT_LIMIT = 40
FRAMES_PER_VIDEO = 12
PAUSE = (4.0, 9.0)  # seconds between Instagram requests

EXIT_BLOCKED = 3

# ---------------------------------------------------------------------------
# Genre buckets
# ---------------------------------------------------------------------------

MISC = "Misc"
BUCKETS = [
    "Shoegaze & Dream Pop",
    "Post-punk & Darkwave",
    "Indie & Alternative",
    "Psych & Kraut",
    "Post-rock & Experimental",
    "Electronic",
    "Hip Hop, R&B & Soul",
    "Folk & Songwriter",
    "Jazz",
    "Metal & Punk",
    "Latin & World",
    MISC,
]

# A profile's styles are tried in order (the first is the main one), then its genres.
STYLE_BUCKETS = {
    "Shoegaze & Dream Pop": [
        "shoegaze", "dream pop", "noise pop", "nu gaze", "blackgaze", "ethereal wave", "slowcore",
        "ambient pop", "chillwave", "space rock",
    ],
    "Post-punk & Darkwave": [
        "post-punk", "post-punk revival", "darkwave", "coldwave", "gothic rock", "new wave", "minimal wave",
        "dance-punk", "no wave", "art punk", "synthwave",
    ],
    "Psych & Kraut": [
        "neo-psychedelia", "psychedelic rock", "psychedelic pop", "psychedelic folk", "krautrock",
        "stoner rock", "acid rock", "garage psych", "desert rock",
    ],
    "Post-rock & Experimental": [
        "post-rock", "math rock", "noise rock", "drone", "experimental rock", "instrumental rock",
        "ambient", "post-metal", "avant-garde", "free improvisation", "sound collage", "modern classical",
    ],
    "Electronic": [
        "trip hop", "downtempo", "idm", "house", "techno", "electronica", "synth-pop", "electropop",
        "electronic", "dance-pop", "breakbeat", "drum and bass", "uk garage", "electroclash",
    ],
    "Hip Hop, R&B & Soul": [
        "hip hop", "rap", "trap", "boom bap", "jazz rap", "alternative hip hop", "pop rap",
        "neo-soul", "alternative r&b", "contemporary r&b", "soul", "funk", "r&b",
    ],
    "Folk & Songwriter": [
        "indie folk", "folk", "folk rock", "singer-songwriter", "alt-country", "americana", "country",
        "chamber folk", "freak folk", "blues", "blues rock",
    ],
    "Jazz": ["jazz", "jazz fusion", "spiritual jazz", "free jazz", "nu jazz", "jazz funk"],
    "Metal & Punk": [
        "post-hardcore", "hardcore", "punk rock", "punk", "garage punk", "pop punk", "emo", "screamo",
        "metal", "alternative metal", "progressive metal", "doom metal", "sludge metal", "black metal",
        "hard rock", "grunge",
    ],
    "Latin & World": [
        "latin pop", "reggaeton", "latin trap", "urbano", "corridos tumbados", "regional mexican",
        "cumbia", "bossa nova", "mpb", "afrobeat", "reggae", "dub", "world",
    ],
    "Indie & Alternative": [
        "indie rock", "indie pop", "alternative rock", "jangle pop", "lo-fi", "bedroom pop", "art pop",
        "art rock", "garage rock", "britpop", "slacker rock", "power pop", "chamber pop", "baroque pop",
        "surf rock", "pop rock", "soft rock", "progressive rock", "indie",
    ],
}
GENRE_BUCKETS = {
    "rock": "Indie & Alternative", "indie": "Indie & Alternative", "pop": "Indie & Alternative",
    "electronic": "Electronic", "hip hop": "Hip Hop, R&B & Soul", "r&b": "Hip Hop, R&B & Soul",
    "soul": "Hip Hop, R&B & Soul", "jazz": "Jazz", "folk": "Folk & Songwriter",
    "country": "Folk & Songwriter", "blues": "Folk & Songwriter", "metal": "Metal & Punk",
    "punk": "Metal & Punk", "latin": "Latin & World", "reggae": "Latin & World", "world": "Latin & World",
    "ambient": "Post-rock & Experimental", "experimental": "Post-rock & Experimental",
}
_STYLE_TO_BUCKET = {s: b for b, styles in STYLE_BUCKETS.items() for s in styles}


def bucket_for(profile: dict | None) -> str | None:
    """The genre bucket of an artist profile, or None when there is no profile."""
    if not profile:
        return None
    for style in profile.get("styles") or []:
        b = _STYLE_TO_BUCKET.get(style.lower().strip())
        if b:
            return b
    for g in profile.get("genres") or []:
        b = GENRE_BUCKETS.get(g)
        if b:
            return b
    return MISC


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state() -> dict:
    state = load(STATE_FILE, {})
    for key in ("posts", "albums", "playlists"):
        state.setdefault(key, {})
    return state


def norm(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[\(\[][^\)\]]*(remaster|deluxe|edition|version|anniversary|expanded|bonus)[^\)\]]*[\)\]]", "", text)
    text = text.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def similar(a: str | None, b: str | None) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def pause() -> None:
    time.sleep(random.uniform(*PAUSE))


# ---------------------------------------------------------------------------
# fetch: Instagram collection
# ---------------------------------------------------------------------------

class Blocked(Exception):
    pass


def ig_session() -> requests.Session:
    if not IG_SESSION_FILE.exists():
        raise Blocked(f"no Instagram cookie file at {IG_SESSION_FILE}")
    cookies = json.loads(IG_SESSION_FILE.read_text())
    if not cookies.get("sessionid"):
        raise Blocked("the cookie file has no sessionid")
    s = requests.Session()
    for name in ("sessionid", "csrftoken", "ds_user_id", "mid", "ig_did", "rur"):
        if cookies.get(name):
            s.cookies.set(name, cookies[name], domain=".instagram.com")
    s.headers.update({
        "User-Agent": cookies.get("user_agent") or (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
        "X-IG-App-ID": "936619743392459",
        "X-CSRFToken": cookies.get("csrftoken", ""),
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://www.instagram.com/",
        "Accept": "*/*",
    })
    return s


def ig_get(s: requests.Session, path: str, params: dict | None = None) -> dict:
    pause()
    try:
        r = s.get(f"https://www.instagram.com/api/v1/{path}", params=params, timeout=30, allow_redirects=False)
    except requests.RequestException as e:
        raise Blocked(f"could not reach Instagram ({type(e).__name__})")
    if r.status_code in (301, 302, 401, 403) or "login" in r.headers.get("Location", ""):
        raise Blocked(f"Instagram wants a new login (HTTP {r.status_code})")
    if r.status_code == 429:
        raise Blocked("Instagram rate limit (HTTP 429)")
    if r.status_code >= 400:
        raise Blocked(f"Instagram error HTTP {r.status_code}")
    try:
        data = r.json()
    except ValueError:
        raise Blocked("Instagram answered with a page instead of data (likely a login or challenge)")
    if data.get("status") == "fail" or data.get("message") in ("checkpoint_required", "challenge_required", "login_required"):
        raise Blocked(f"Instagram refused: {data.get('message', 'fail')}")
    return data


def find_collection(s: requests.Session, name: str) -> str:
    params = {"collection_types": '["ALL_MEDIA_AUTO_COLLECTION","MEDIA","AUDIO_AUTO_COLLECTION"]'}
    wanted = norm(name)
    names = []
    while True:
        data = ig_get(s, "collections/list/", params)
        for c in data.get("items", []):
            names.append(c.get("collection_name", ""))
            if norm(c.get("collection_name")) == wanted:
                return str(c["collection_id"])
        if not data.get("more_available") or not data.get("next_max_id"):
            break
        params["max_id"] = data["next_max_id"]
    sys.exit(f"No collection named {name!r}. Found: {', '.join(names) or 'none'}")


def media_parts(m: dict) -> list[dict]:
    """The images and videos of one post (a carousel has several)."""
    items = m.get("carousel_media") or [m]
    parts = []
    for i, it in enumerate(items):
        if it.get("video_versions"):
            parts.append({"kind": "video", "url": it["video_versions"][0]["url"], "n": i})
        cands = (it.get("image_versions2") or {}).get("candidates") or []
        if cands:
            # The video's cover still is also useful (it often shows the album art).
            parts.append({"kind": "image", "url": cands[0]["url"], "n": i})
    return parts


def download(s: requests.Session, url: str, dest: Path) -> bool:
    pause()
    try:
        with s.get(url, timeout=120, stream=True) as r:
            r.raise_for_status()
            with dest.open("wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
        return True
    except requests.RequestException:
        dest.unlink(missing_ok=True)
        return False


def cmd_fetch(args) -> None:
    state = load_state()
    posts = state["posts"]
    try:
        s = ig_session()
        coll = state.get("collection_id") or find_collection(s, COLLECTION_NAME)
        state["collection_id"] = coll
        new, max_id, pages, reached_end = [], None, 0, False
        while len(new) < args.limit:
            data = ig_get(s, f"feed/collection/{coll}/posts/", {"max_id": max_id} if max_id else None)
            pages += 1
            items = [it.get("media", it) for it in data.get("items", [])]
            fresh = [m for m in items if m.get("code") and m["code"] not in posts]
            new += fresh[: args.limit - len(new)]
            # Once the backlog is done, a page with nothing new means we're caught up.
            if state.get("backlog_done") and not fresh:
                break
            if not data.get("more_available") or not data.get("next_max_id"):
                reached_end = True
                break
            max_id = data["next_max_id"]
    except Blocked as e:
        print(f"BLOCKED: {e}")
        sys.exit(EXIT_BLOCKED)

    if reached_end:
        state["backlog_done"] = True
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    failed = 0
    for m in new:
        code = m["code"]
        d = WORK_DIR / code
        d.mkdir(parents=True, exist_ok=True)
        files = []
        for p in media_parts(m):
            ext = "mp4" if p["kind"] == "video" else "jpg"
            f = d / f"{p['kind']}_{p['n']}.{ext}"
            if download(s, p["url"], f):
                files.append(f.name)
            else:
                failed += 1
        user = m.get("user") or {}
        post = {
            "shortcode": code,
            "url": f"https://www.instagram.com/p/{code}/",
            "account": user.get("username"),
            "caption": (m.get("caption") or {}).get("text") or "",
            "taken_at": datetime.fromtimestamp(m.get("taken_at", 0), timezone.utc).date().isoformat(),
            "media_type": {1: "image", 2: "video", 8: "carousel"}.get(m.get("media_type"), "other"),
            "files": files,
            "music": _reel_music(m),
        }
        save(d / "post.json", post)
        posts[code] = {"account": post["account"], "url": post["url"], "fetched_at": now_iso(), "status": "fetched"}
    state["last_fetch"] = now_iso()
    save(STATE_FILE, state)
    pending = "backlog done" if state.get("backlog_done") else "more backlog left for next run"
    print(f"Fetched {len(new)} new post(s) from {pages} page(s); {failed} file(s) failed; {pending}.")


def _reel_music(m: dict) -> str | None:
    """The reel's attached sound, if any. Often just background music, so only a hint."""
    info = ((m.get("clips_metadata") or {}).get("music_info") or {}).get("music_asset_info") or {}
    if info.get("title"):
        return f"{info.get('display_artist', '')} - {info['title']}".strip(" -")
    return None


def cmd_ingest(args) -> None:
    """Record posts that the browser route read (cloud/browser/music_tips.js igFeed output)."""
    data = load(Path(args.file), {})
    items = data.get("posts", data) if isinstance(data, dict) else data
    state = load_state()
    posts = state["posts"]
    new = 0
    for p in items:
        code = p.get("shortcode")
        if not code or code in posts:
            continue
        d = WORK_DIR / code
        d.mkdir(parents=True, exist_ok=True)
        taken = p.get("taken_at")
        post = {
            "shortcode": code,
            "url": f"https://www.instagram.com/p/{code}/",
            "account": p.get("account"),
            "caption": p.get("caption") or "",
            "taken_at": datetime.fromtimestamp(taken, timezone.utc).date().isoformat() if taken else None,
            "media_type": p.get("media_type"),
            "slides": p.get("slides"),
            "videos": p.get("videos"),
            "music": p.get("music"),
            "files": [],
            "via": "browser",
        }
        save(d / "post.json", post)
        posts[code] = {"account": post["account"], "url": post["url"], "fetched_at": now_iso(), "status": "fetched", "via": "browser"}
        new += 1
    if isinstance(data, dict) and data.get("done"):
        state["backlog_done"] = True
    state["last_fetch"] = now_iso()
    save(STATE_FILE, state)
    left = "backlog done" if state.get("backlog_done") else "more backlog left for next run"
    print(f"Recorded {new} new post(s) from the browser; {left}.")


def cmd_seen(args) -> None:
    """The shortcodes already handled, as a JSON list to pass to igFeed."""
    print(json.dumps(sorted(load_state()["posts"])))


# ---------------------------------------------------------------------------
# prepare / crop: frames, grids, transcripts
# ---------------------------------------------------------------------------

def ffmpeg(*args: str) -> bool:
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]).returncode == 0


def duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def has_audio(video: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout.strip()
    return bool(out)


def make_frames(video: Path) -> list[str]:
    """FRAMES_PER_VIDEO evenly spaced frames plus one contact sheet (sheet_<n>.jpg)."""
    stem = video.stem.replace("video_", "")
    dur = duration(video) or 30.0
    fps = FRAMES_PER_VIDEO / max(dur, 1.0)
    pattern = video.parent / f"frame_{stem}_%02d.jpg"
    ffmpeg("-i", str(video), "-vf", f"fps={fps:.4f},scale=720:-2", "-frames:v", str(FRAMES_PER_VIDEO), str(pattern))
    sheet = video.parent / f"sheet_{stem}.jpg"
    ffmpeg("-i", str(video), "-vf", f"fps={fps:.4f},scale=360:-2,tile=4x3:padding=6:color=white",
           "-frames:v", "1", str(sheet))
    return sorted(p.name for p in video.parent.glob(f"frame_{stem}_*.jpg")) + ([sheet.name] if sheet.exists() else [])


def crop_grid(image: Path, n: int) -> list[str]:
    out = []
    for row in range(n):
        for col in range(n):
            dest = image.parent / f"{image.stem}_r{row + 1}c{col + 1}.jpg"
            if ffmpeg("-i", str(image), "-vf", f"crop=iw/{n}:ih/{n}:iw*{col}/{n}:ih*{row}/{n}", str(dest)):
                out.append(dest.name)
    return out


_whisper = None


def transcribe(video: Path) -> str | None:
    global _whisper
    if not has_audio(video):
        return None
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    if _whisper is None:
        _whisper = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    wav = video.with_suffix(".wav")
    if not ffmpeg("-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(wav)):
        return None
    segments, info = _whisper.transcribe(str(wav), vad_filter=True, beam_size=1)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    wav.unlink(missing_ok=True)
    # Music without speech comes out empty or as a few filler words.
    return text if len(text.split()) >= 3 else ""


def cmd_prepare(args) -> None:
    if not WORK_DIR.exists():
        sys.exit("Nothing fetched yet.")
    try:
        import faster_whisper  # noqa: F401
        stt = True
    except ImportError:
        stt = False
        print("faster-whisper is not installed (uv sync --extra tips); skipping transcripts.")
    done = 0
    for post_file in sorted(WORK_DIR.glob("*/post.json")):
        post = load(post_file, {})
        if post.get("prepared"):
            continue
        d = post_file.parent
        frames, transcripts = [], {}
        for video in sorted(d.glob("video_*.mp4")):
            frames += make_frames(video)
            if stt:
                t = transcribe(video)
                if t is not None:
                    transcripts[video.name] = t
        post.update({"frames": frames, "transcripts": transcripts, "prepared": True})
        save(post_file, post)
        done += 1
    print(f"Prepared {done} post(s) in {WORK_DIR}.")


def cmd_crop(args) -> None:
    print("\n".join(crop_grid(Path(args.image), args.grid)))


# ---------------------------------------------------------------------------
# search: Tidal candidates for Claude's guesses
# ---------------------------------------------------------------------------

def account_prior(accounts: dict, account: str | None) -> dict:
    """Share of each bucket among the account's past matches, plus its seed buckets."""
    a = accounts.get(account or "", {})
    counts = dict(a.get("buckets", {}))
    for b in a.get("seed_buckets", []):
        counts[b] = counts.get(b, 0) + 3
    total = sum(counts.values())
    return {b: round(c / total, 2) for b, c in counts.items()} if total else {}


def album_entry(album, profiles: dict) -> dict:
    artist = album.artist
    profile = profiles.get(str(artist.id)) if artist else None
    return {
        "album_id": album.id,
        "title": album.name,
        "version": album.version,
        "artist": artist.name if artist else None,
        "artist_id": artist.id if artist else None,
        "type": album.type,
        "tracks": album.num_tracks,
        "year": album.release_date.year if album.release_date else None,
        "popularity": album.popularity,
        "has_profile": profile is not None,
        "bucket": bucket_for(profile),
        "styles": (profile or {}).get("styles"),
    }


def candidates_for(session, guess: dict, profiles: dict, prior: dict) -> list[dict]:
    import tidalapi

    artist, album, track = guess.get("artist"), guess.get("album"), guess.get("track")
    found: dict[int, dict] = {}
    if track and not album:
        # A song was named: offer the albums it appears on (the run adds the whole album).
        for t in session.search(f"{artist or ''} {track}".strip(), models=[tidalapi.media.Track], limit=10).get("tracks", []):
            if similar(t.name, track) < 0.6 or (artist and similar(t.artist.name if t.artist else "", artist) < 0.6):
                continue
            if t.album is not None:
                a = session.album(t.album.id)
                found.setdefault(a.id, {**album_entry(a, profiles), "via_track": t.name})
        out = []
        for c in found.values():
            s_artist = similar(c["artist"], artist) if artist else 0.5
            score = 0.6 * s_artist + (0.25 if c["type"] == "ALBUM" else 0.1) + 0.05 * prior.get(c["bucket"], 0)
            score += 0.1 * min((c["popularity"] or 0) / 100, 1)
            out.append({**c, "score": round(score, 3), "match": {"artist": round(s_artist, 2), "track": c["via_track"]}})
        out.sort(key=lambda c: c["score"], reverse=True)
        return dedupe_versions(out)[:6]
    if album:
        q = f"{artist or ''} {album}".strip()
        for a in session.search(q, models=[tidalapi.album.Album], limit=15).get("albums", []):
            found.setdefault(a.id, album_entry(a, profiles))
    if artist and (not album or max((similar(c["title"], album) for c in found.values()), default=0) < 0.85):
        # Only an artist was named, or the album search missed: go through the artist's discography.
        for ar in session.search(artist, models=[tidalapi.artist.Artist], limit=3).get("artists", []):
            if similar(ar.name, artist) < 0.85:
                continue
            for a in (ar.get_albums() or [])[:40]:
                found.setdefault(a.id, album_entry(a, profiles))
    out = []
    for c in found.values():
        s_artist = similar(c["artist"], artist) if artist else 0.5
        s_album = similar(c["title"], album) if album else 0.5
        score = 0.55 * s_album + 0.35 * s_artist
        score += 0.05 if c["type"] == "ALBUM" else 0
        score += 0.05 * prior.get(c["bucket"], 0)  # tie-breaker from the account's history
        score += 0.02 * min((c["popularity"] or 0) / 100, 1)
        out.append({**c, "score": round(score, 3), "match": {"artist": round(s_artist, 2), "album": round(s_album, 2)}})
    out.sort(key=lambda c: c["score"], reverse=True)
    return dedupe_versions(out)[:6]


def dedupe_versions(cands: list[dict]) -> list[dict]:
    """Tidal lists the same record several times (explicit/clean, remasters). Keep the best of each."""
    seen, out = set(), []
    for c in cands:
        key = (c["artist_id"], norm(c["title"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def cmd_search(args) -> None:
    import tidal_sync

    guesses = load(Path(args.guesses), [])
    profiles = load(PROFILES_FILE, {})
    accounts = load(ACCOUNTS_FILE, {})
    session = tidal_sync.get_session()
    out = []
    for post in guesses:
        account = post.get("account") or (load(WORK_DIR / post["shortcode"] / "post.json", {}).get("account"))
        prior = account_prior(accounts, account)
        items = []
        for g in post.get("items", []):
            try:
                cands = candidates_for(session, g, profiles, prior)
            except Exception as e:  # one failed search shouldn't stop the run
                cands, g = [], {**g, "error": f"{type(e).__name__}: {e}"}
            items.append({**g, "candidates": cands})
        out.append({"shortcode": post["shortcode"], "account": account, "account_prior": prior, "items": items})
    dest = Path(args.out) if args.out else Path(args.guesses).with_name("candidates.json")
    save(dest, out)
    missing = sorted({(c["artist"], c["artist_id"]) for p in out for i in p["items"] for c in i["candidates"][:1]
                      if not c["has_profile"] and c["artist_id"]}, key=lambda x: x[0] or "")
    print(f"Wrote {dest} ({sum(len(p['items']) for p in out)} guesses).")
    if missing:
        print("Top candidates without an artist profile:")
        for name, aid in missing:
            print(f"  {aid}  {name}")


# ---------------------------------------------------------------------------
# apply: add albums to bucket playlists
# ---------------------------------------------------------------------------

def playlist_write(session, playlist_id: str, write):
    """Run write(playlist) on a freshly loaded playlist, retrying on 412 (stale ETag)."""
    for attempt in range(6):
        try:
            return write(session.playlist(playlist_id))
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code != 412 or attempt == 5:
                raise
            time.sleep(2 ** attempt)


def playlist_name(bucket: str, n: int) -> str:
    return f"{PLAYLIST_PREFIX}{bucket}" + (f" {n}" if n > 1 else "")


def target_playlist(session, state: dict, bucket: str, n_tracks: int) -> dict:
    """The bucket's current playlist, or a new numbered one if this album would push it past the cap."""
    lists = state["playlists"].setdefault(bucket, [])
    current = lists[-1] if lists else None
    if current:
        try:
            current["tracks"] = session.playlist(current["id"]).num_tracks
        except Exception:
            pass  # keep the stored count
        if current["tracks"] == 0 or current["tracks"] + n_tracks <= PLAYLIST_CAP:
            return current
    n = len(lists) + 1
    name = playlist_name(bucket, n)
    existing = next((p for p in session.user.playlists() if p.name == name), None)
    desc = (f"Albums from one saved Instagram list post ({bucket[len(LIST_PREFIX):]})." if bucket.startswith(LIST_PREFIX)
            else f"Albums recommended in my saved Instagram music tips ({bucket}).")
    pl = existing or session.user.create_playlist(name, desc + " Added automatically, never removed.")
    try:
        if session.playlist(pl.id).public:
            pl.set_playlist_private()
    except Exception:
        pass  # new playlists are private by default
    entry = {"id": pl.id, "name": name, "tracks": pl.num_tracks or 0, "url": f"https://tidal.com/playlist/{pl.id}",
             "created_at": now_iso()}
    lists.append(entry)
    return entry


def with_backoff(fn, tries: int = 6):
    """Retry a Tidal call that hit the rate limit (TooManyRequests), waiting longer each time."""
    import time
    for k in range(tries):
        try:
            return fn()
        except Exception as e:
            if "TooManyRequests" not in type(e).__name__ or k == tries - 1:
                raise
            time.sleep(min(60, 5 * 2 ** k))


def all_tracks(album) -> list:
    tracks, offset = [], 0
    while True:
        page = album.tracks(limit=100, offset=offset)
        tracks += page
        if len(page) < 100:
            return tracks
        offset += 100


def learn_account(accounts: dict, account: str | None, bucket: str) -> None:
    if not account:
        return
    a = accounts.setdefault(account, {"buckets": {}, "posts": 0})
    a.setdefault("buckets", {})
    a["buckets"][bucket] = a["buckets"].get(bucket, 0) + 1
    a["posts"] = a.get("posts", 0) + 1
    a["last_match"] = date.today().isoformat()


def cmd_apply(args) -> None:
    import tidal_sync

    decisions = load(Path(args.decisions), [])
    state = load_state()
    profiles = load(PROFILES_FILE, {})
    accounts = load(ACCOUNTS_FILE, {})
    session = tidal_sync.get_session()
    today = date.today().isoformat()
    added, repeats, unmatched, skipped, failed = [], [], [], [], []

    for d in decisions:
        code = d["shortcode"]
        post_info = state["posts"].setdefault(code, {})
        account = d.get("account") or post_info.get("account")
        albums = [a for a in (d.get("albums") or []) if a.get("album_id")]
        list_name = d.get("list")
        list_state = state.setdefault("lists", {}).setdefault(list_name, {"posts": [code], "albums": []}) if list_name else None
        if not albums and d.get("skip"):
            skipped.append({"shortcode": code, "account": account, "reason": d.get("reason", "")})
            post_info.update({"status": "skipped", "reason": d.get("reason", ""), "processed_at": now_iso()})
            continue
        if not albums:
            unmatched.append({"shortcode": code, "account": account, "url": post_info.get("url"), "reason": d.get("reason", "")})
            post_info.update({"status": "unmatched", "reason": d.get("reason", ""), "processed_at": now_iso()})
            continue
        results = []
        for a in albums:
            aid = str(a["album_id"])
            try:
                album = with_backoff(lambda: session.album(int(aid)))
                artist = album.artist
                if list_state is not None and aid in list_state["albums"]:
                    repeats.append({"shortcode": code, "title": album.name, "artist": artist.name})
                    results.append({"album_id": aid, "status": "already added"})
                    continue
                if list_state is None and aid in state["albums"]:
                    state["albums"][aid]["posts"] = sorted(set(state["albums"][aid]["posts"]) | {code})
                    repeats.append({"shortcode": code, "title": album.name, "artist": artist.name})
                    results.append({"album_id": aid, "status": "already added"})
                    continue
                profile = profiles.get(str(artist.id))
                # The artist profile decides; the run's own bucket only fills in when there is none.
                bucket = bucket_for(profile) or (a.get("bucket") if a.get("bucket") in BUCKETS else None)
                flag = None
                if list_name:
                    bucket = LIST_PREFIX + list_name
                if bucket is None:
                    prior = account_prior(accounts, account)
                    bucket = max(prior, key=prior.get) if prior else MISC
                    flag = "no artist profile; bucket guessed from the account"
                tracks = [t for t in with_backoff(lambda: all_tracks(album)) if getattr(t, "available", True)]
                if not tracks:
                    failed.append(f"{artist.name} - {album.name}: no playable tracks")
                    continue
                ids = [str(t.id) for t in tracks]
                if args.dry_run:
                    lists = state["playlists"].get(bucket) or [{"name": playlist_name(bucket, 1), "url": None, "tracks": 0}]
                    pl = dict(lists[-1])
                    ids = []
                else:
                    pl = target_playlist(session, state, bucket, len(tracks))
                for i in range(0, len(ids), 100):
                    batch = ids[i:i + 100]
                    playlist_write(session, pl["id"], lambda p: p.add(batch, allow_duplicates=False, limit=100))
                pl["tracks"] += len(ids)
                confidence = a.get("confidence", "medium")
                row = {
                    "shortcode": code, "post_url": post_info.get("url"), "account": account,
                    "album_id": aid, "title": album.name, "artist": artist.name, "artist_id": artist.id,
                    "year": album.release_date.year if album.release_date else None, "tracks": len(tracks),
                    "bucket": bucket, "playlist": pl["name"], "playlist_url": pl["url"],
                    "confidence": confidence, "source": a.get("source"), "note": a.get("note") or flag,
                    "low_confidence": confidence == "low" or bool(flag),
                }
                added.append(row)
                if list_state is not None:
                    list_state["albums"].append(aid)
                    results.append({"album_id": aid, "status": "added", "playlist": pl["name"]})
                    continue
                state["albums"][aid] = {"title": album.name, "artist": artist.name, "bucket": bucket,
                                        "playlist": pl["name"], "added": today, "posts": [code],
                                        "confidence": confidence}
                learn_account(accounts, account, bucket)
                results.append({"album_id": aid, "status": "added", "playlist": pl["name"]})
            except Exception as e:
                failed.append(f"{code} album {aid}: {type(e).__name__}: {e}")
                results.append({"album_id": aid, "status": "failed"})
        post_info.update({"status": "matched", "albums": results, "processed_at": now_iso()})

    backlog_left = not state.get("backlog_done")
    run = {"date": today, "ran_at": now_iso(), "added": added, "already_added": repeats,
           "unmatched": unmatched, "skipped": skipped, "failed": failed, "backlog_left": backlog_left}
    if args.dry_run:
        print("Dry run: nothing written to Tidal or to the state files.")
    else:
        state["last_apply"] = now_iso()
        save(STATE_FILE, state)
        save(ACCOUNTS_FILE, accounts)
        dest, n = RUNS_DIR / f"{today}-music-tips.json", 2
        while dest.exists():  # a second run on the same day keeps the first one's log
            dest, n = RUNS_DIR / f"{today}-music-tips-{n}.json", n + 1
        save(dest, run)
    print(f"Added {len(added)} album(s) | already there {len(repeats)} | unmatched {len(unmatched)} | not music {len(skipped)} | failed {len(failed)}")
    for f in failed:
        print("  failed:", f)
    print("\n" + phone_message(run))


def phone_message(run: dict) -> str:
    added, unmatched = run["added"], run["unmatched"]
    if not added and not unmatched and not run.get("skipped"):
        return "No new music tips this week."
    lines = []
    if added and len(added) > 15:
        # A big batch (e.g. the backlog): counts per playlist, and only the matches worth checking.
        lines.append(f"{len(added)} albums from your music tips:")
        per: dict[str, int] = {}
        for r in added:
            per[r["playlist"]] = per.get(r["playlist"], 0) + 1
        lines += [f"- {name}: {n}" for name, n in sorted(per.items(), key=lambda x: -x[1])]
        low = [r for r in added if r["low_confidence"]]
        if low:
            lines.append(f"\nWorth a check ({len(low)}):")
            lines += [f"- {r['artist']}: {r['title']}" + (f" ({r['note']})" if r.get("note") else "") for r in low]
    elif added:
        lines.append(f"{len(added)} album{'s' if len(added) != 1 else ''} from your music tips:")
        for r in added:
            mark = " ⚠︎ check" if r["low_confidence"] else ""
            lines.append(f"- {r['artist']}: {r['title']} → {r['playlist']}{mark}")
    if unmatched:
        lines.append(f"\nCouldn't identify {len(unmatched)} post{'s' if len(unmatched) != 1 else ''}:")
        lines += [f"- {u['url'] or u['shortcode']} ({u['reason'] or 'no match'})" for u in unmatched]
    if run.get("skipped"):
        n = len(run["skipped"])
        lines.append("\nSkipped 1 post that wasn't a music tip." if n == 1 else f"\nSkipped {n} posts that weren't music tips.")
    if run.get("backlog_left"):
        lines.append("\nMore of the backlog follows next week.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# cookie: install the Instagram cookie from an uploaded file
# ---------------------------------------------------------------------------

COOKIE_NAMES = ("sessionid", "csrftoken", "ds_user_id", "mid", "ig_did", "rur")


def parse_cookies(text: str) -> dict:
    """Accept JSON ({"sessionid": ...} or a browser export list), a Cookie header, or name=value lines."""
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, list):  # browser-extension export: [{"name": ..., "value": ...}]
            data = {c.get("name"): c.get("value") for c in data if isinstance(c, dict)}
        if isinstance(data, dict):
            return {k: str(v) for k, v in data.items() if k in COOKIE_NAMES + ("user_agent",) and v}
    except ValueError:
        pass
    out = {}
    for m in re.finditer(r"([a-z_]+)\s*[=:\t ]\s*\"?([^;\s\"]+)", text):
        if m.group(1) in COOKIE_NAMES:
            out[m.group(1)] = m.group(2)
    return out


def cmd_cookie(args) -> None:
    cookies = parse_cookies(Path(args.file).read_text(errors="ignore"))
    if not cookies.get("sessionid"):
        sys.exit("No sessionid found in that file.")
    IG_SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    IG_SESSION_FILE.write_text(json.dumps(cookies, indent=2) + "\n")
    IG_SESSION_FILE.chmod(0o600)
    print(f"Saved cookies ({', '.join(sorted(cookies))}) to {IG_SESSION_FILE}.")
    if args.check:
        try:
            s = ig_session()
            coll = find_collection(s, COLLECTION_NAME)
            print(f"Cookie works; found the collection {COLLECTION_NAME!r}.")
            state = load_state()
            state["collection_id"] = coll
            save(STATE_FILE, state)
        except Blocked as e:
            print(f"BLOCKED: {e}")
            sys.exit(EXIT_BLOCKED)


# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("cookie"); s.add_argument("file"); s.add_argument("--check", action="store_true"); s.set_defaults(fn=cmd_cookie)
    s = sub.add_parser("fetch"); s.add_argument("--limit", type=int, default=DEFAULT_LIMIT); s.set_defaults(fn=cmd_fetch)
    s = sub.add_parser("ingest"); s.add_argument("file"); s.set_defaults(fn=cmd_ingest)
    s = sub.add_parser("seen"); s.set_defaults(fn=cmd_seen)
    s = sub.add_parser("prepare"); s.set_defaults(fn=cmd_prepare)
    s = sub.add_parser("crop"); s.add_argument("image"); s.add_argument("--grid", type=int, default=3); s.set_defaults(fn=cmd_crop)
    s = sub.add_parser("search"); s.add_argument("guesses"); s.add_argument("--out"); s.set_defaults(fn=cmd_search)
    s = sub.add_parser("apply"); s.add_argument("decisions"); s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_apply)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
