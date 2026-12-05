# Weekly music tips run

You are running unattended, woken by a scheduled routine. Nobody is watching, so never stop to ask questions: make the call, note it in the decisions file, and carry on. Start from the files on main, not from memory.

Goal: read the new posts in Alfred's saved Instagram collection "music tips", work out which album each one recommends, and add the full albums to private Tidal playlists sorted into the 12 genre buckets in `cloud/music_tips.py` (`BUCKETS`). Only add, never remove. Skip posts that aren't music recommendations (production tutorials, guitar lessons) with a reason; read the caption before opening anything, since many captions name the albums outright.

## Setup
1. Begin with `update_status` ("Weekly music tips run") and keep it current.
2. `git fetch origin main && git checkout -B main origin/main`. Results are committed straight to `main`.
3. `uv sync -q` (add `--extra tips` only when you fall back to the cookie route, for speech-to-text).

## 1. Read the collection (browser on Alfred's computer)
Instagram refuses data requests from cloud addresses, so the run reads the collection in the built-in browser on Alfred's Mac, where he is logged in (`mcp__remote-devices__Claude_Browser__browser_repl`; load the `built-in-browser` skill first).
1. `uv run python cloud/music_tips.py seen` prints the shortcodes already handled.
2. In `browser_repl`, paste the whole of `cloud/browser/music_tips.js` as one script and end it with `var tab = await igTab();`. Keep using that `tab`.
3. Run `var r = await igFeed(tab, "<collection_id from cloud/data/music_tips.json>", <seen list>, 40, null, <true once backlog_done is true>); console.log(JSON.stringify(r));`. If `r.cut` is true, call it again with `startAt = r.next` and merge the posts. If `r.error` says not JSON or HTTP 401/403, Instagram logged him out (see "If the browser can't be used").
4. Save the result as `cloud/runs/tmp/music_tips/browser_posts.json` (`{"posts": [...], "done": r.done}`) and run `uv run python cloud/music_tips.py ingest cloud/runs/tmp/music_tips/browser_posts.json`.

Media stays in the browser: the browser tool hides Instagram's signed media links, so you read images and video frames by looking. `await igLook(tab, "<shortcode>", <slides>)` shows every slide of a carousel and 4 frames of each video (pass `frames = 1` for a quick look at a long carousel). A slide that comes out black hadn't painted yet: call it again with `from` set to that slide. Use `tab.zoom([...])` for small text. For videos, `await igScan(tab, "<shortcode>")` is more reliable than igLook's frames: it seeks without playing and returns only frames that changed; call it again with `{start: <returned time>, nav: false}` for the rest of a long video, and use a larger `every` (5 to 7 seconds) for talking-head videos. Captions, comments and the post's music sticker often name what a video only shows, so read those first. A list post with more than about 20 items (a 100-album topster, a year's 100 favourite songs) is not added automatically: leave it out of decisions.json, so it stays "fetched". In the reply, ask Alfred separately for each one whether it should get its own playlist. Name the account, say what the list is and give its rough size. If he says yes, it goes into its own playlist named after the post (e.g. "Tips · List · Duncan's movie albums"), not into the genre buckets. To fill one, give its decisions.json entry `"list": "<playlist name>"` (the name goes after "Tips · List · "); its albums then skip the genre buckets and the account learning, and an album already in a genre playlist is still added to the list playlist. Songs in a song list are added as the album each song is on. There is no audio on this route, so a tip that is only spoken stays unmatched unless the reel has burned-in subtitles.

### If the browser can't be used
If the browser tools are missing (the Claude desktop app is closed or his Mac is off) or Instagram logged him out there, try the cookie route once: `uv run python cloud/music_tips.py fetch`, then `prepare` (frames, contact sheets and transcripts, which you read with the Read tool). Exit code 3 means Instagram refused that too. Then skip the week and start the reply with `Music tips skipped:` and the reason, e.g. "the Claude desktop app was closed" or "please log in to Instagram again in the browser pane".

## 2. Prepare (cookie route only)
`uv run python cloud/music_tips.py prepare` writes, per video, 12 frames, a contact sheet `sheet_<n>.jpg` (the 12 frames tiled 4x3) and a transcript in `post.json` (`transcripts`, empty when there's no speech).

## 3. Identify (you)
Work through the posts in order. For each one, go down this cascade and stop as soon as you're confident:
1. **Caption**: artist and album named in the text, hashtags or a tracklist.
2. **On-screen text**: `igLook` (browser) or the contact sheet (cookie route), then single frames or a zoom when text is small.
3. **Covers**: identify album art in images and frames. A 3x3 grid of covers recommends every album in it: zoom into each cell (browser) or run `uv run python cloud/music_tips.py crop <image> --grid 3` (cookie route) and identify each one.
4. **Speech**: burned-in subtitles in the frames, or the transcript on the cookie route. Whisper garbles names, so treat it as sound-alike hints and confirm with Tidal.
5. `post.json` `music` is the reel's attached sound. It's often just background music, so use it only when it agrees with the other signals.

Some posts recommend several albums (lists, grids); record each. A post may only name an artist: then pick the album the post points at (cover shown, "their debut", a year), otherwise the artist's best-known album.
The account matters: `cloud/data/ig_accounts.json` shows which buckets each account has posted (and any seeds Alfred wrote). A shoegaze account's "Hum" is more likely the 90s space rock band than anything else.

Write `cloud/runs/tmp/music_tips/guesses.json`:
`[{"shortcode", "account", "items": [{"artist", "album" (or null), "track"?, "source": "caption|frame|cover|audio", "certainty": 0-1}]}]`
When a post names songs rather than albums, give `track` (and no `album`): the search then offers the album each song is on, and the whole album gets added.

## 4. Check against Tidal
`uv run python cloud/music_tips.py search cloud/runs/tmp/music_tips/guesses.json` writes `candidates.json`: up to 6 Tidal albums per guess with a score, the bucket (from the artist profile), and the account's bucket history. Pick the right album per item. Prefer the original album over deluxe or remaster versions. If a record isn't on Tidal, leave it out and give the reason.

**Artist profiles.** The search prints top candidates without a profile in `cloud/data/artist_profiles.json`. For each artist you pick that has none, write a profile as described in `cloud/prompts/profiles.md` into `cloud/runs/tmp/profiles.json` and run `python3 cloud/concerts.py profiles-merge cloud/runs/tmp/profiles.json`. The bucket comes from the profile's styles (first one that maps wins), then its genres. If a profile you see is clearly wrong or stale, fix it the same way. When a run brings more than about 10 new artists, write profiles only for those with a Tidal bio and give the rest a `"bucket"` on the decision (from the post's context and the account), so the run stays manageable. A profile, when there is one, always decides the bucket.

Write `cloud/runs/tmp/music_tips/decisions.json`:
`[{"shortcode", "account", "albums": [{"album_id", "confidence": "high|medium|low", "source", "note"?, "bucket"?}], "reason"?}]`
Use an empty `albums` list with a `reason` for posts you couldn't identify (not on Tidal, unreadable, spoken only). For posts that aren't music recommendations at all (tutorials, gear, memes), also set `"skip": true`. Confidence: high = named in text or a clearly readable cover, and Tidal matches; medium = one weaker signal that Tidal confirms; low = a guess. Low ones are still added, but flagged in the summary.

## 5. Apply
`uv run python cloud/music_tips.py apply cloud/runs/tmp/music_tips/decisions.json` adds each album's tracks to its bucket's playlist. Playlists are private and named "Tips · <bucket>". When an album would push a playlist past 120 tracks, a new "Tips · <bucket> 2" (3, ...) is started. Albums already added are skipped. This step also updates the account history and writes `cloud/runs/<date>-music-tips.json`, then prints the phone message.

## Finishing up
1. Delete `cloud/runs/tmp/`, then commit everything under `cloud/` with `music tips: weekly run <YYYY-MM-DD>` and `git push origin main` (on rejection: `git pull --rebase origin main`, push again).
2. Post one `reply` in the thread, which is what reaches Alfred's phone: the phone message `apply` printed, prefixed with the skip line if that applied. Don't narrate the run.

## Cookie
The cookie lives at `/mnt/project-files/instagram/session.json` (never committed, never printed or posted). To refresh it, Alfred uploads a text file in the thread holding `sessionid`, `csrftoken` and `ds_user_id` from a browser where he's logged in (DevTools → Application → Cookies → instagram.com, or a cookie-export extension). Install it with `uv run python cloud/music_tips.py cookie /mnt/project-files/uploads/hearth/<file id> --check`, then delete the uploaded copy.
