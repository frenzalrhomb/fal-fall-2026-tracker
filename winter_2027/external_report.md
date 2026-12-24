# External evidence coverage

These are independent features, not FAL points.
A source being implemented does not mean it has successfully collected data.

| Source | Last attempt UTC | Collected | Expected | Status |
|---|---|---:|---:|---|
| anilist | — | — | — | Not attempted |
| reddit | — | — | — | Not attempted |
| youtube | 2026-12-24T09:50:01.587185+00:00 | 7 | 7 | success |

## Limits

- AniList titles are matched by MAL ID; missing matches stay missing. Scores retain the 0–100 scale.
- AniList current franchise statistics are today's priors, not historical preseason observations.
- Reddit is a bounded sample of the latest 100 r/anime posts, limited to seven days; title matches need review. It is not a complete mention count or sentiment analysis.
- Reddit scores may be fuzzed; comments are total comments, not unique participants or MAL episode-discussion users.
- YouTube requires YOUTUBE_API_KEY. Trailer links can be discovered from AniList; channels need review before treating them as official.
- X, Google Trends, complete MAL forum participation and MAL favorites are not collected.
- Access denials pause that source. No automatic auth workaround or repeated denied requests.

## Reddit evidence candidates

| MAL ID | Post | Score | Comments | Observed UTC |
|---|---|---:|---:|---|

## YouTube trailer market and language evidence

Comment percentages are bounded first-page samples of up to 100 top-level threads. Relevant and recent samples are not estimates of every comment or every viewer.
Channel market is inferred unless the video is marked verified in youtube_registry.json.

| Anime | Channel | Market | Video | Views | Views/day | Likes | Comments | Relevant EN / JP | Recent EN / JP | Sample n | Observed UTC |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Kininatteru Hito ga Otoko ja Nakatta | Crunchyroll | english_western | [The Guy She Was Interested In Wasn't a Guy at All \| Official Trailer \| Crunchyroll](https://www.youtube.com/watch?v=2KPFnP1othM) | 8,829,655 | — | 221,141 | 4,071 | 95% / 0% | 66% / 0% | 100/100 | 2026-12-24T09:50:02.103797+00:00 |
| Sakamoto Days 2nd Season | Netflix Anime | english_global | [SAKAMOTO DAYS Season 2 \| Official Trailer \| Netflix Anime](https://www.youtube.com/watch?v=EwWkyHaSmkE) | 2,248,007 | — | 26,370 | 952 | 74% / 0% | 61% / 1% | 100/100 | 2026-12-24T09:50:04.033304+00:00 |
| Guimi Zhi Zhu: Wu Mian Ren Pian | Crunchyroll | english_western | [Lord of Mysteries Season 2 \| Official Trailer \| Crunchyroll](https://www.youtube.com/watch?v=pm0sk3Mx1a0) | 1,389,348 | — | 31,362 | 1,954 | 82% / 0% | 55% / 0% | 100/100 | 2026-12-24T09:50:04.813141+00:00 |
| Shishite Ikiru SSS-kyuu Hunter | HAYATE Inc.チャンネル | japanese | [TVアニメ『死して生きるSSS級ハンター』本PV｜2027年1月6日放送開始](https://www.youtube.com/watch?v=AcUK2UCwxrk) | 939,697 | — | 1,766 | 137 | 40% / 31% | 43% / 32% | 99/100 | 2026-12-24T09:50:02.725035+00:00 |
| Marriagetoxin 2nd Season | バンダイナムコフィルムワークス チャンネル | japanese | [TVアニメ『マリッジトキシン』第2期メインPV](https://www.youtube.com/watch?v=ZomfvjCytlY) | 680,958 | — | 6,235 | 215 | 24% / 64% | 18% / 62% | 100/100 | 2026-12-24T09:50:06.047563+00:00 |
| Kakunaru Ue wa | Crunchyroll | english_western | [Now That We Draw \| Official Trailer \| Crunchyroll](https://www.youtube.com/watch?v=YkAwZkeBAJg) | 54,856 | — | 1,899 | 88 | 78% / 0% | 78% / 0% | 54/55 | 2026-12-24T09:50:05.454874+00:00 |
| Shishite Ikiru SSS-kyuu Hunter | HAYATE Inc.チャンネル | japanese | [TVアニメ『死して生きるSSS級ハンター』第2弾PV｜2027年1月放送](https://www.youtube.com/watch?v=C6ecZk2mHqA) | 35,264 | — | 502 | 53 | 32% / 32% | 32% / 32% | 40/40 | 2026-12-24T09:50:03.307893+00:00 |

### Interpretation safeguards

- English/Japanese labels are conservative heuristics. Short, emoji-only and uncertain text stays ambiguous.
- Only aggregate sample counts are retained; comment text and commenter identities are not stored.
- Regional mirrors are separate exposure signals. Their audiences may overlap, so their lifetime views are not added into MAL totals.
- Compare daily acceleration within the same video and channel market; do not rank titles on raw cross-channel views alone.

