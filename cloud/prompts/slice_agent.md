# Venue calendar sweep: instructions for one slice

<!-- Template for the weekly sweep's slice agents. The lead copies it to cloud/runs/tmp/AGENT.md, replacing {TODAY} and {HORIZON}, and appends cloud/prompts/lessons.md. -->

Today is {TODAY}. Horizon: {TODAY} to {HORIZON} inclusive. Repo root: /home/user/concert_agent.

Your slice is `cloud/runs/tmp/slice_N.json` (N given in your prompt): a list of venues with `name`, `city`, `url`, `notes`. Read each venue's `notes` first; they say how to read that site and override anything generic below.

## What to do
For every venue in your slice, fetch its `url` with WebFetch (follow pagination/month pages up to the horizon) and extract every **music** event in the horizon (concerts, live acts, festival lineups). Skip comedy, theatre, readings, film, talks, quizzes, plain DJ/party nights, courses and jam sessions. Aggregators (petzi, stadtkonzerte) list many venues: use each event's real venue and city, and keep only events in the area below. Keep tribute shows but put "tribute" in the title.

Ask WebFetch for a complete list with exact dates (YYYY-MM-DD; infer years from weekdays), full performer names including support acts, and each event's own URL. When a page is too big, ask for compact one-line output, split the request by month, or read the rest with an offset.

Budget: at most 14 WebFetch calls in total (slice 1: 18, for Kaserne). Use WebSearch only if a calendar can't be read at all. Don't retry a site that refuses automated reading more than once; note it instead. If WebFetch says it served a stale stored copy, say so in venuefix notes.

## Slice-specific extras
- Slice 1, Kaserne Basel: follow its notes (homepage `?start=&end=` windows). Record each event with the window start as `date` plus `"date_window": "start..end"`; keep the event slug URL. Use monthly windows if the budget allows.
- Slice 5 also reads these petzi organiser pages: Bogen F 136227, Kammgarn 19, Gaswerk 65, Royal Baden 225, Eisenwerk 87 (`https://www.petzi.ch/de/organiser/<id>/`), and stadtkonzerte /konzertnews per its notes.
- Slice 6 (festivals): extract the lineup of any edition inside the horizon; use the festival's first day as `date` (plus `date_window`) when no day is given per act. Skip festivals whose notes put the next edition after the horizon unless the notes are older than a month.
- Known refusals, don't fetch: Mascotte, Exil, Stadion Letzigrund, PostFinance Arena, Schüür, Palace. Lucerne Open Air has no URL; skip.

## Area
German-speaking Switzerland (ZH, BE, LU, UR, SZ, OW, NW, GL, ZG, SO, BS, BL, SH, AR, AI, SG, GR, AG, TG), Oberwallis (Gampel, Zermatt, Visp, Brig), Biel/Bienne and Fribourg/Freiburg (incl. Düdingen). Out: Geneva, Vaud, Neuchâtel, Jura, Ticino, French-speaking Valais.

## Output (write all three files, even if empty)
- `cloud/runs/tmp/events_N.json`: JSON list of `{"title", "date": "YYYY-MM-DD", "venue", "city", "url"}` (plus optional `"date_window"`). `venue` must be the exact `name` from the slice for slice venues.
- `cloud/runs/tmp/venuefix_N.json`: JSON object `{"<venue name>": {"url"?: "...", "notes": "..."}}` only for venues whose URL or reading method should change, or whose notes need a correction (write the full new notes text, keeping what is still useful).
- `cloud/runs/tmp/pending_N.json`: JSON list of venue names you could not read because the fetch budget or rate limit ran out (not sites that refuse automated reading).

Finish with a short report: events per venue, anything filtered or uncertain, source problems.

## Lessons
