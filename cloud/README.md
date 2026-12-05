# Cloud concert workflow

A scheduled, cloud-hosted version of the concert agent. Claude runs it as two scheduled routines that wake the project thread "Concert runs". Private projects can't start fresh sessions on a schedule, and that thread was started on the environment with Tidal access. The Python scripts in the repo root still work for local runs. This folder is self-contained and doesn't touch them.

| Routine | When (Zurich time) | What it does |
|---|---|---|
| Weekly sweep | Mondays, morning | Syncs Tidal favorites, reads the calendars of the venues and open airs in `data/venues.json`, and matches them against favorites. It also verifies matches and rechecks tracked shows. |
| Monthly deep pass | First Sunday of the month | Syncs favorites (with bios), researches every artist not checked in 30 days, writes a bio and tags for new favorites, and re-verifies all tracked shows. |

Each run ends by:
- updating `data/concerts.json` (the full state, with history per show),
- writing `runs/<date>-<kind>.json` (what was new or changed),
- republishing the report page, whose fixed URL is in `config.json` (all upcoming shows within six months, new and changed ones flagged),
- committing to `main`, and posting a reply in the thread (which the Claude app pushes to the phone) that lists only the new and changed shows.

## New releases
A separate weekly routine wakes the project thread "New releases" on Friday afternoons and follows `prompts/releases.md`. `releases.py` lists the albums, EPs and singles of every Tidal favorite and reports the ones not seen before that came out in the last 30 days (or that Tidal lists ahead of their date). It refills the Tidal playlist "New from my favorites" with that week's new tracks, renders `report/releases.html` (published to `releases_artifact_url` in `config.json`), and keeps every release it has seen in `data/releases.json`.

## Music tips
A weekly routine (Sunday mornings) follows `prompts/music_tips.md`. Instagram refuses data requests from cloud addresses, so the run reads the saved collection "Musictips" in the built-in browser on Alfred's Mac, where he is logged in, using `browser/music_tips.js`. It takes up to 40 new posts per run, and the Claude desktop app must be open. Claude identifies the recommended albums from the caption, on-screen text, covers (3x3 grids too) and burned-in subtitles. Each guess is checked against Tidal search, and ties are broken by the account's genre history. The full albums are then added to private playlists "Tips · <bucket>" in 12 genre buckets taken from `data/artist_profiles.json`. A playlist that would pass 120 tracks continues in "… 2", "… 3", and so on. Albums are only ever added, never removed. If the browser isn't available, the run tries the cookie route (`music_tips.py fetch`, with audio transcripts) once and otherwise skips the week.

## Scope
German-speaking Switzerland, plus Biel and Fribourg, from today to six months ahead, open airs included. See `prompts/lessons.md`.

## Files
| Path | Purpose |
|---|---|
| `prompts/weekly.md`, `prompts/monthly.md` | What each routine run does (the routine prompt points here) |
| `prompts/common.md` | Setup, parallelism, publishing, commit and notification steps shared by both |
| `prompts/profiles.md` | How to research an artist's bio and tags |
| `prompts/lessons.md` | Verification rules distilled from `../notes.md` |
| `tidal_sync.py` | Favorites sync using `TIDAL_REFRESH_TOKEN` (no interactive login) |
| `concerts.py` | Deterministic bookkeeping: `due`, `match`, `mark`, `merge`, `report` |
| `data/favorite_artists.json` | Favorites plus research status (custom fields are preserved) |
| `data/artist_profiles.json` | Bio, genres, styles and origin per favorite artist, keyed by Tidal ID (see `prompts/profiles.md`). Committed, unlike `favorite_artists.json` |
| `data/venues.json` | Venues, open airs and aggregators to sweep. Runs fix and extend it |
| `data/concerts.json` | All tracked shows |
| `releases.py`, `prompts/releases.md` | Weekly new-releases check |
| `data/releases.json` | Every release seen so far, with status and first-seen date |
| `music_tips.py`, `prompts/music_tips.md`, `browser/music_tips.js` | Weekly Instagram music tips → Tidal genre playlists |
| `data/music_tips.json` | Seen posts, added albums and the playlists per bucket |
| `data/ig_accounts.json` | Genre history per Instagram account. Add `"seed_buckets": ["Shoegaze & Dream Pop"]` to an account to seed it |
| `runs/` | One summary per run |
| `report/index.html` | The rendered report that gets published |

## Setup
- **Cloud environment.** Network access set to Custom with `api.tidal.com`, `auth.tidal.com` and `login.tidal.com` allowed (the device login works without `link.tidal.com`). Claude's web fetch goes through the same egress policy, so venue calendars are only readable with Network access set to Full (with Custom, runs fall back to web-search snippets).
- **Tidal token.** Run `uv run python -u cloud/tidal_sync.py --login` once in the "Concert runs" thread and approve the printed link. The refresh token is saved to the project's private shared folder (`/mnt/project-files/tidal/tidal_session.json`, never committed). A `TIDAL_REFRESH_TOKEN` environment variable, if set, takes precedence.
- **Instagram cookie.** Upload a text file with `sessionid`, `csrftoken` and `ds_user_id` in the music tips thread. `music_tips.py cookie <file> --check` saves it to `/mnt/project-files/instagram/session.json` (never committed) and checks that the collection is reachable. The network allowlist needs `www.instagram.com`, `*.cdninstagram.com` and `*.fbcdn.net` (and `huggingface.co` for the first Whisper model download).
- **Changing the schedule or prompts.** The routines only say "follow `cloud/prompts/<kind>.md`", so edits to these files take effect on the next run.

## Local dry run
```bash
TIDAL_REFRESH_TOKEN=... uv run python cloud/tidal_sync.py
python3 cloud/concerts.py due | head
python3 cloud/concerts.py report && open cloud/report/index.html
```
