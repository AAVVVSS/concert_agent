# Monthly artist research: instructions for one batch

<!-- Template for the monthly pass's research agents. The lead copies it to cloud/runs/tmp/RESEARCH.md, replacing {TODAY} and {HORIZON}, and appends cloud/prompts/lessons.md. -->

Today is {TODAY}. Horizon: {TODAY} to {HORIZON} inclusive. Repo root: /home/user/concert_agent.

Your batch is `cloud/runs/tmp/batch_N.json` (N in your prompt): a list of `{"id", "name"}` favourite artists. Profiles (bio, origin, active years) for most of them are in `cloud/data/artist_profiles.json`, keyed by id as a string: read the entries for your batch first, to identify the right act and skip dead ones.

## For each artist
1. **Activity.** Use the profile, or a quick search if there is none. Deceased solo artists and definitively disbanded bands: `permanently_inactive: true`, no concert search. Otherwise decide `active` (true/false) with a short `active_reason`.
2. **Shows.** For active artists, look for concerts inside the horizon in the area below, open airs included. Good queries: `"<artist>" Zürich 2027`, `"<artist>" Konzert Schweiz`, `"<artist>" tour 2027 Switzerland`. Batch several artists into one query when they are obscure (e.g. `"A" OR "B" OR "C" Schweiz Konzert 2027`). Open a page only when a result suggests a Swiss date. Prefer event-specific pages (venue event page, petzi, detour.songkick.com/concerts, bandsintown.com/e). Watch for namesakes: check the act matches the profile.

Budget: at most 20 WebSearch and 10 WebFetch calls for the whole batch. Spend more on well-known touring acts, less on obscure or inactive ones. If you run out, mark the remaining artists with `"active": null` and say so; they'll be researched again next month.

## Area
German-speaking Switzerland (ZH, BE, LU, UR, SZ, OW, NW, GL, ZG, SO, BS, BL, SH, AR, AI, SG, GR, AG, TG), Oberwallis (Gampel, Zermatt, Visp, Brig), Biel/Bienne and Fribourg/Freiburg (incl. Düdingen). Out: Geneva, Vaud, Neuchâtel, Jura, Ticino, French-speaking Valais.

## Output (write both files, even if empty)
- `cloud/runs/tmp/researched-N.json`: `[{"id", "active", "active_reason", "permanently_inactive"}]`, one per artist in the batch (skip artists with `"active": null` entirely, so they stay due).
- `cloud/runs/tmp/candidates-N.json`: `[{"artist_id", "artist_name", "date": "YYYY-MM-DD", "venue", "city", "kind": "concert"|"openair", "url", "status": "confirmed"|"tentative"|"festival_pending", "notes"}]` for Swiss shows in the horizon, with the source in `notes`.

Finish with a short report: shows found (with sources), artists marked inactive, anything uncertain, budget used.

## Lessons
