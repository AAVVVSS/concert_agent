# Weekly music tips run

You are running unattended, woken by a scheduled routine. Nobody is watching, so never stop to ask questions: make the call, note it in the decisions file, and carry on. Start from the files on main, not from memory.

Goal: read the new posts in Alfred's saved Instagram collection "music tips", work out which album each one recommends, and add the full albums to private Tidal playlists sorted into the 12 genre buckets in `cloud/music_tips.py` (`BUCKETS`). Only add, never remove.

## Setup
1. Begin with `update_status` ("Weekly music tips run") and keep it current.
2. `git fetch origin main && git checkout -B main origin/main`. Results are committed straight to `main`.
3. `uv sync -q --extra tips` (the extra brings faster-whisper for speech-to-text).

## 1. Fetch
`uv run python cloud/music_tips.py fetch` pulls up to 40 posts it hasn't seen into `cloud/runs/tmp/music_tips/<shortcode>/` (`post.json` with caption and account, plus `image_*.jpg` / `video_*.mp4`). It pauses between requests on purpose. While the backlog lasts, each run takes the next 40.
- **Exit code 3 (BLOCKED)** means Instagram refused the cookie. Use the browser fallback below, and start the final reply with `Instagram cookie needs a refresh:` plus how to upload a new one (see "Cookie" below).
- If it says there is no Tidal token, follow the Tidal login steps in `cloud/prompts/common.md`, post the link and stop.

### Browser fallback
Use the built-in browser on Alfred's computer (`mcp__remote-devices__Claude_Browser__*`; load the `built-in-browser` skill first). If those tools are missing, his computer is off: post the cookie line, skip this week and stop.
Open `https://www.instagram.com/<his username>/saved/` and the "music tips" collection. For each post not in `cloud/data/music_tips.json` (`posts`), up to 40, open it, read the caption text and account name from the page, and take screenshots of the post (for a reel, 3-4 screenshots while it plays; for a carousel, each slide). Save them as `image_<n>.png` in `cloud/runs/tmp/music_tips/<shortcode>/` with a `post.json` like the fetch step writes (`shortcode`, `url`, `account`, `caption`, `files`). Add the posts to `music_tips.json` under `posts` with `"status": "fetched"`. Audio isn't available this way, so spoken-only tips stay unmatched.

## 2. Prepare
`uv run python cloud/music_tips.py prepare` writes, per video, 12 frames, a contact sheet `sheet_<n>.jpg` (the 12 frames tiled 4x3) and a transcript in `post.json` (`transcripts`, empty when there's no speech).

## 3. Identify (you)
Work through the posts in order. For each one, go down this cascade and stop as soon as you're confident:
1. **Caption**: artist and album named in the text, hashtags or a tracklist.
2. **On-screen text**: read the contact sheet first, then single frames when text is small.
3. **Covers**: identify album art in images and frames. When an image is a grid of covers, run `uv run python cloud/music_tips.py crop <image> --grid 3` (or `--grid 2`/`4`) and identify each crop. A grid post recommends every album in it.
4. **Speech**: the transcript. Whisper garbles names, so treat it as sound-alike hints and confirm with Tidal.
5. `post.json` `music` is the reel's attached sound. It's often just background music, so use it only when it agrees with the other signals.

Some posts recommend several albums (lists, grids); record each. A post may only name an artist: then pick the album the post points at (cover shown, "their debut", a year), otherwise the artist's best-known album.
The account matters: `cloud/data/ig_accounts.json` shows which buckets each account has posted (and any seeds Alfred wrote). A shoegaze account's "Hum" is more likely the 90s space rock band than anything else.

Write `cloud/runs/tmp/music_tips/guesses.json`:
`[{"shortcode", "account", "items": [{"artist", "album" (or null), "source": "caption|frame|cover|audio", "certainty": 0-1}]}]`

## 4. Check against Tidal
`uv run python cloud/music_tips.py search cloud/runs/tmp/music_tips/guesses.json` writes `candidates.json`: up to 6 Tidal albums per guess with a score, the bucket (from the artist profile), and the account's bucket history. Pick the right album per item. Prefer the original album over deluxe or remaster versions. If a record isn't on Tidal, leave it out and give the reason.

**Artist profiles.** The search prints top candidates without a profile in `cloud/data/artist_profiles.json`. For each artist you pick that has none, write a profile as described in `cloud/prompts/profiles.md` into `cloud/runs/tmp/profiles.json` and run `python3 cloud/concerts.py profiles-merge cloud/runs/tmp/profiles.json`. The bucket comes from the profile's styles (first one that maps wins), then its genres. If a profile you see is clearly wrong or stale, fix it the same way. Use `"bucket"` on a decision only when the profile can't express it.

Write `cloud/runs/tmp/music_tips/decisions.json`:
`[{"shortcode", "account", "albums": [{"album_id", "confidence": "high|medium|low", "source", "note"?, "bucket"?}], "reason"?}]`
Use an empty `albums` list with a `reason` for posts you couldn't identify (not music, not on Tidal, unreadable). Confidence: high = named in text or a clearly readable cover, and Tidal matches; medium = one weaker signal that Tidal confirms; low = a guess. Low ones are still added, but flagged in the summary.

## 5. Apply
`uv run python cloud/music_tips.py apply cloud/runs/tmp/music_tips/decisions.json` adds each album's tracks to its bucket's playlist. Playlists are private and named "Tips · <bucket>". When an album would push a playlist past 120 tracks, a new "Tips · <bucket> 2" (3, ...) is started. Albums already added are skipped. This step also updates the account history and writes `cloud/runs/<date>-music-tips.json`, then prints the phone message.

## Finishing up
1. Delete `cloud/runs/tmp/`, then commit everything under `cloud/` with `music tips: weekly run <YYYY-MM-DD>` and `git push origin main` (on rejection: `git pull --rebase origin main`, push again).
2. Post one `reply` in the thread, which is what reaches Alfred's phone: the phone message `apply` printed, prefixed with the cookie line if that applied. Don't narrate the run.

## Cookie
The cookie lives at `/mnt/project-files/instagram/session.json` (never committed, never printed or posted). To refresh it, Alfred uploads a text file in the thread holding `sessionid`, `csrftoken` and `ds_user_id` from a browser where he's logged in (DevTools → Application → Cookies → instagram.com, or a cookie-export extension). Install it with `uv run python cloud/music_tips.py cookie /mnt/project-files/uploads/hearth/<file id> --check`, then delete the uploaded copy.
