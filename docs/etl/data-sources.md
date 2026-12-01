# Data sources

Where the ETL gets its inputs, which sources feed which collections, and
which files are hand-curated vs. scraped vs. auto-generated. The transport
layer ([`horsetrader/transport/`](../../horsetrader/transport/)) is the only
place that retrieves upstream bytes: network sources route through `UmaClient`,
and installed-client files route through `SteamFile`.

## Sources at a glance

| Source | Protocol | Feeds | Owned by |
| --- | --- | --- | --- |
| Gametora | HTTP + Selenium (some pages are JS-rendered) | Characters, Trainees, Supports, Races, Courses, Racetracks, Banners, Stories, JP event dates | `@transcend` (uses `@shakur`) |
| Umapyoi | HTTP | Character / Trainee enrichment | `@transcend` (uses `@shakur`) |
| Wikiru | HTTP | JP event dates for the event types Gametora doesn't cover (Showtime, …) | `@transcend` |
| Umamusume Global client | Steam/Proton files + SQLite | Skill definitions and official EN text (spike) | `@transcend` (uses `@shakur`) |
| `config/*.yaml` | Local YAML | Consolidated per-event corpora (JP + EN dates, names, overrides); JP scenarios corpus | `@transcend` (`extractors/static/`) |
| `references/announcements/*.jpg` | Local images | Human-eye source for EN overlay updates in `config/yaml/` | (manual) |
| `config/img/stories/*.png` | Local images | Story event banners, consumed by ETL via `extractors/static/stories.py` | (manual) |

Cache lives at the repo root `.cache/` (resolved from the repo root, not
`HORSETRADER_TARGET`). Binary assets and index pages have separate TTLs
(see [`horsetrader/enums/CacheTime`](../../horsetrader/enums/)).

Installed client databases are copied into `.cache/databases/<client>/`;
extractors never open the live game files. Global (`3224770`) and JP (`3564400`)
Steam app ids and the shared library roots live in
[`config/system/system.ini`](../../config/system/system.ini). A cached database
younger than 24 hours is used directly. Older copies are MD5-compared with the
installed file, then touched when unchanged or atomically replaced when changed.

## Umamusume Global client

The initial client-database spike lives in
[`horsetrader/extractors/umamusume/`](../../horsetrader/extractors/umamusume/).
The physical catalog and evidence-backed relationship maps live in
[`docs/database/`](../database/).
`Umamusume.skills()` reads `skill_data` from `master/master.mdb` and joins the
Global English name and description from `text_data` categories 47 and 48. It
returns the complete client row plus `skill-<id>` identity and Cygames
correlation; no skill model or baked contract is established by this spike.

The skill extractor selects the Global client explicitly. The JP client is
configured as a separate source and cache namespace, but extraction requires it
to have completed its first content sync and populated the same game-data path.

The second cached database, `meta`, is an encrypted asset catalogue. The
transport copies it losslessly but the skill extractor does not need to open it.

## Stable-key scheme

The key vocabulary (`<type>-<body>`, the full namespace table) is the **etl↔site
contract** — canonical home in [../contract.md](../contract.md#stable-key-scheme-shared-id-vocabulary).
Every model id is a [`StableKey`](../../horsetrader/core/stable_key.py). What
follows are the ETL-side rules for *assigning* those keys.

Notes that are load-bearing, not cosmetic:

- **Entity ids stay in the body.** The game id is the genuinely stable anchor;
  the prefix is added at construction via a `KEY_PREFIX` ClassVar on each entity
  model. The slug after it is human-readable garnish (banner pickups resolve
  by the Gametora master id in `correlations`, never the slug — see
  [`banner.py`](../../horsetrader/models/events/banner.py)).
- **Calendar beats are first-class event types, not synthetic anchors.**
  Holidays and anniversaries now bake as `holiday` / `anniversary` records with
  their own stable keys. Golden Week, New Year, and proven marketing tie-ins all
  share the `holiday` record shape.
- **Curated YAML keys are these stable keys byte-for-byte.** An
  `extractors/static/*.py` `_KEY_PATTERN` selects each corpus's rows by this
  shape — change a key format and its pattern moves with it.
- **Reward keys are not stable keys.** They're a fixed serialisation vocab
  bundled under an event's `rewards` object (`{"free_carats": 2160,
  "support_tickets": 2, …}`) — bare + pluralised, since the `rewards` wrapper
  already namespaces them, so the client reads one object rather than scanning
  top-level keys. A repeating bonus appears under `generator`
  (`{"free_carats": 564, "repeat": 10}`).

## Gametora

The primary scraper target. Some pages are static HTML and fetched via
plain HTTP; others (notably the scenarios page) are JS-rendered React and
require the headless Chrome path on `UmaClient.get(..., chrome=True)`.

Extractors live in [`horsetrader/extractors/gametora/`](../../horsetrader/extractors/gametora/):

- `characters.py` / `character.py` — character index + detail.
- `trainees.py` / `trainee.py` — trainee (outfit) records, two-pass image
  inference. Detail-page caches use the parsed release date for progressive
  expiry: new cards refresh frequently, then back off as they settle.
- `supports.py` / `support.py` — support card index + detail. Image URLs
  inferred from `support_id`; both JP and EN detail pages use release-aware
  progressive caching (the EN mirror inherits the release parsed from JP):
  - thumb: `…/supports/support_card_s_{id}.png`
  - art: `…/supports/tex_support_card_{id}.png`
- `banners.py` — banner records, JP dates parsed into `Period`s, mixed
  trainee/support typing under the same gacha-history page.
- `races.py` — the JP/EN race index. Repeated rows with one banner id fold into
  one named `Race`; every JP career-class + half-month row is retained as a
  nested `RaceOccurrence`. Debut, Maiden, and EX rows are generated pseudo-races
  and stay outside the named-fixture collection.
- `racetracks.py` — JP/EN racetrack identity plus the per-racetrack course
  pages. Courses carry venue, surface, distance, optional inner/outer variant,
  and diagram. A race occurrence resolves by `(racetrack, surface, distance)`;
  the three live ambiguities (Kyoto turf 1400/1600 and Niigata turf 2000) map to
  their outer courses because GameTora confirms no scenario races use the inner
  configurations. Any new unresolved ambiguity fails loud.
- `story.py` — story-event index + detail pages (`GametoraStories` and
  `GametoraStory` in one file). Both are JS-rendered and require
  `chrome=True`. The index (`/ja/umamusume/events/story-events`) yields
  `title_jp` and `art_url` (hero image reconstructed from the
  `thumb_title` URL). Each detail page is fetched twice — once at `/ja/…`
  for the JST period timestamps, `icon_url`, `trainee_ids`, and
  `support_ids`; once at `/umamusume/…` (EN locale) for `title_en` (with
  the `" Story Event"` suffix stripped).
- `dates.py` — Gametora-specific date parsing helpers (timestamps stamped
  12:00 JST — see [domain.md](../domain.md) for why).

The **JS-rendered scenarios page is off-limits** — see
[`config/yaml/scenarios.yaml`](#static-yaml-files) below.

## Umapyoi

Lighter scraper used for enrichment after the Gametora pass. Hits the
character detail endpoint, list and mapping/tag resolution endpoints, and
the outfit endpoint during trainee enrichment. Also exposes the raw news API
(`/api/v1/news` and `/api/v1/news/{id}`) as a cacheable JSON surface for
scripts and future EN-overlay work. `services.News` consumes that full raw
corpus and exposes a compact queryable article index (`announce_id`,
`label_name_en`, `title`, `title_english`, `post_at`) for model enrichment; it
deliberately does **not** materialise news into project entities yet. Hands
records back to the appropriate `_enrich_…` method on each `TracenModels`.

Umapyoi JSON leaves opt into progressive caching where the payload supplies a
trustworthy clock: support cards use `start_date`, character details use the
newer of `modified_gmt` / `date_gmt`, and news details use the newer of
`update_at` / `post_at`. Outfit lists carry no release/update timestamp and are
growing per-character collections, so they deliberately retain `CacheTime.LEAF`.
All Umapyoi index/list discovery endpoints retain their fixed index TTL.

## Wikiru

A **fallback** JP source ([`horsetrader/extractors/wikiru/`](../../horsetrader/extractors/wikiru/)),
used live for the event types Gametora has no structured surface for — Showtime
today, and the recurring competitive events to come (League of Heroes, Racing
Carnival, Trainer Skills Test, Dream Team, Masters Challenge). One
static HTML page, the イベント一覧 event-history index, fetched via plain
`UmaClient.get` (no chrome) and parsed with lxml.

Every event type is anchored under its own heading there, each followed by one
`style_table` of `No. | 開催期間 | イベント名` rows. The extractor matches a
section by heading **text**, never by pukiwiki's auto-generated anchor id
(`#zc99932e` — a content hash that churns when the hand-edited page changes),
then parses the first table that follows. `_section_rows` is the generic core;
per-type methods (`showtimes()`, …) are thin wrappers.

Wikiru is **hand-edited, not a database table**, so the scrapers are
deliberately tolerant: a row whose 開催期間 cell doesn't yield a JST period is
warned and skipped, the wave dash is matched in all its variants (〜 ～ ~), and
the routinely-omitted end-year (incl. New-Year rollover) is inferred. This is
the warn-and-skip stance for scraped input — the EN overlay in `config/yaml/`
is what fails loud. JP is the substrate; the curated `en:` block is the overlay
(the Champions Meeting split).

## Static YAML files

Hand-curated and scraper-immune. The loaded corpus lives under
[`config/yaml/`](../../config/yaml/) (read via `Config().curated_yaml`); **every
`*.yaml` there is auto-merged by the store — no whitelist.** Reference-only or
not-yet-wired files sit in [`config/pending/`](../../config/pending/) instead,
outside the loaded set.

| File | Status | Purpose |
| --- | --- | --- |
| [`config/yaml/golden_week.yaml`](../../config/yaml/golden_week.yaml) | **Consolidated.** | Golden Week holiday records keyed `holiday-golden-week-YYYY`, with optional region-agnostic `rewards:` / `banner:` plus `jp:` / `en:` blocks holding FQ ISO windows. Read by `extractors/static/golden_week.py` into `Holiday` events. |
| [`config/yaml/christmas.yaml`](../../config/yaml/christmas.yaml) | **Consolidated.** | Reward-bearing Christmas campaigns keyed `holiday-christmas-YYYY`. Empty campaign phases are omitted; modellable phases carry a JP window, shared rewards/banner, and an optional confirmed EN overlay. Read by `extractors/static/christmas.py` into `Holiday` events. |
| [`config/yaml/new_year.yaml`](../../config/yaml/new_year.yaml) | **Consolidated.** | New Year holiday records keyed `holiday-new-year-YYYY`, with nested `countdown:` lead-ins and optional phase-specific `banner:` art. Main events and countdowns bake as `Holiday` records; countdown EN windows are derived from the main New Year launch when needed. |
| [`config/yaml/marketing.yaml`](../../config/yaml/marketing.yaml) | **Consolidated.** | Marketing tie-in holiday records keyed `holiday-marketing-<slug>`, with the same JP + optional EN overlay, shared `rewards:`, and optional `banner:` shape as Golden Week. Used once Global proves a JP marketing campaign transfers with the same login/reward behaviour. Read by `extractors/static/marketing.py` into `Holiday` events. |
| [`config/yaml/stories.yaml`](../../config/yaml/stories.yaml) | **Consolidated.** | EN overlay for the Gametora-scraped JP story corpus. Each entry has an `en:` block with FQ ISO `start:` / `end:` (22:00 UTC) and an optional `name:` overriding Gametora's scraped EN title (fansub default; replaced with the Cygames-official title when shipped). YAML keys are zero-padded stable keys (`story-NNN`). Joined by `Static.story_period()` + `Static.story_name_override()`. |
| [`config/yaml/banners.yaml`](../../config/yaml/banners.yaml) | **Consolidated.** | EN confirmed banner periods, keyed by `<id>-banner`, each under an `en:` block with FQ ISO `start` / `end` (22:00 UTC). Read by `extractors/static/banners.py` (via the merged store); stamps a UTC `Period` onto the matching `Banner` at extraction time. A banner absent here stays predicted unless its documented JP-only occurrence carries `predictable: false`. Where Global reshuffled a JP banner, an optional `en.contents:` list of entity stable keys **replaces** the Gametora (JP) pickups wholesale — e.g. the 2nd Anniversary folded JP `banner-30155` into `banner-30151` (the absorbed banner gets `predictable: false`). Keys must resolve to entities of the banner's kind or the bake fails loud; JP rate overrides survive only for keys still listed. |
| [`config/yaml/scenarios.yaml`](../../config/yaml/scenarios.yaml) | **Consolidated.** | Full JP scenarios corpus + EN overlay, keyed by zero-padded stable key (`scenario-NN`, release order). Each entry has a `jp:` block (`name`, JP `start` 12:00 JST), an `en:` block (`name` = EN title; `start` 22:00 UTC, present only once it's on Global), and a region-agnostic `art:` URL. Read by `extractors/static/scenarios.py`. Used directly because Gametora's scenarios page is JS-rendered, brittle, and not worth scraping. |
| [`config/yaml/anniversaries.yaml`](../../config/yaml/anniversaries.yaml) | **Consolidated.** | JP anniversary corpus + EN overlay, keyed `anniversary-N_M` (e.g. `anniversary-1_0`, `anniversary-0_5`). Dates-only ground truth (verified vs wikiru + umamusume.com): each entry has a `jp:` block (`start` 12:00 JST) and an optional `en:` block (`start` 22:00 UTC, present only once on Global). Read by `extractors/static/anniversaries.py` into the `Anniversaries` collection — a scenario-shaped point launch, no longer an `Anchor`. Anniversary reward streams are co-located under their mission keys in the same file. |
| [`config/yaml/factor_studies.yaml`](../../config/yaml/factor_studies.yaml) | **Consolidated.** | EN confirmed windows for Agnes Tachyon's Sparks for Science (JP 因子研究, "tachyons"), keyed `factorstudies-NNN` (the wikiru-scrape stable key), each under an `en:` block with FQ ISO `start` / `end` (UTC). Read by `extractors/static/factor_studies.py`; an occurrence absent here stays predicted by the fallthrough. |
| [`config/yaml/showtimes.yaml`](../../config/yaml/showtimes.yaml) | **Consolidated.** | EN overlay + region-agnostic `rewards` for the finite Fuji Kiseki Showtime series, keyed `showtime-NNN`. JP runs are scraped from Wikiru; the `en:` block carries the UTC window + EN `name`. Both occurrences are confirmed (the series was never repeated), so there is **no predictor**. Read by `extractors/static/showtimes.py`. |

### Consolidated yaml shape

`golden_week.yaml`, `christmas.yaml`, `new_year.yaml`, `marketing.yaml`, `stories.yaml`,
`scenarios.yaml`, `anniversaries.yaml`, and `banners.yaml` all follow it (the
split `jp.*` / `en.*` forms are fully retired). The pattern:

```yaml
<stable-key>:
  <region-agnostic field>: ...   # e.g. holidays' `rewards:`
  jp:
    start: 2022-01-01T05:00:00+09:00   # FQ ISO timestamp, JST offset
    name: ...                          # per-region fields nested here
  en:
    start: 2026-01-27T22:00:00+00:00   # FQ ISO timestamp, UTC
    name: ...                          # optional, overrides jp.name on EN
```

Rules:

- **Top-level keys are stable keys**, byte-for-byte. No upstream-vendor
  formats (Gametora's unpadded `story-1` becomes the padded stable
  `story-001`), no normalisation step in the loader.
- **Region blocks** (`jp:` / `en:`) hold per-region fields. Which blocks
  are required depends on the entity: holidays require `jp:`, stories
  require `en:`. The blocks are not optional in their required role;
  fail-loud on missing.
- **Timestamps are fully qualified** — date, time, and offset all in the
  YAML. Drop-time conventions (NY 05:00 JST, GW 12:00 JST, EN 22:00 UTC)
  are documented in each file's header comment but enforced by the data.
  Loader cross-validates that the offset matches the block's expected
  zone (`jp.start.tzinfo == JST`, `en.start.tzinfo == UTC`).
- **Names**: `jp.name` is the JP title; `en.name` is the EN title, preferred
  for EN display when present. (Whether a given `en.name` is a community fansub
  or the official Cygames wording is a data-quality matter, not the loader's
  concern — it just reads the string.) Stories differ in *mechanism*:
  `stories.yaml`'s `en.name` overrides the live Gametora-scraped title at
  extraction, rather than sitting beside a curated JP name.
- **Region-agnostic fields** (e.g. holidays' `rewards:` login-bonus block,
  scenarios' `art:` URL) sit at the top level alongside the region blocks.
  Loaders pull these via `store.shared()`.
- **Scope is the directory, not the filename.** Everything in `config/yaml/`
  loads — no whitelist, no per-file marking. Out-of-scope files live elsewhere,
  in `config/pending/` (not yet wired).
- **Fail loud**: curated YAML is hand-typed. Validation failures raise
  `ValueError` with `<path>: <entity> '<key>' <field> ...` so the
  editor sees the error on the next pipeline run while the YAML is
  still open in their IDE. No `warning + skip` for curated YAML.

#### Loader split: store primitives vs. entity logic

[`extractors/static/store.py`](../../horsetrader/extractors/static/store.py)
holds the generic layer — **a single merged keystore.** It globs every
`*.yaml` in `config/yaml/` (no whitelist — drop a file in and it's loaded) and
merges them into one in-memory corpus keyed by stable key. **Filenames are
organisational, never semantic:** a key resolves the same wherever it's
authored, and loaders ask for *their* entries **by key pattern**, not by file —
so entries can move between files freely. The API:

- `select(pattern)` — the keys matching a stable-key shape (e.g.
  `^scenario-\d{2}$`), corpus-wide. Each loader's pattern claims a disjoint
  slice; this is the only "which rows are mine" query.
- `overlay(key, locale)` — per-(key, locale) block, or `None`.
- `shared(key)` — region-agnostic top-level fields on the entry.
- `find(key)` — the raw entry for any stable key (cross-corpus lookup).
- `source()` — generic provenance (the corpus directory); loaders and models
  never name a file.
- `load(filename)` — low-level single-file parser; backs the merge.
- `require_zone(value, expected, label)` — fail-loud tz validator.

A stable key defined in two files fails loud at merge time (keys are
globally unique by design). Each entity loader (`anniversaries.py`,
`scenarios.py`, `stories.py`, `banners.py`, and the holiday loaders) drives
these with its own `_KEY_PATTERN`, required regions, and output container shape.
The philosophy is **work from the back**: the merge lifted itself into
`store.py` only once the region loaders rhymed on the per-region shape.

#### Per-file extras

- Scenario keys: `scenario-NN`, zero-padded **release-order** integers. The
  display order on Gametora occasionally differs from release order — the
  `art:` URLs for `scenario-03` and `scenario-04` are deliberately swapped
  relative to Gametora's display order. Don't "fix" them.
- Banner keys (`banners.yaml`): `<gametora-id>-banner` (e.g.
  `30002-banner`).

### Out-of-scope holding pen

[`config/pending/`](../../config/pending/) holds YAML the ETL doesn't read yet —
reference data and anything staged for a near-term port (today: discovered
trainer-card backgrounds, anniversary reward drafts). Loose reference scraps
belong in [`../references/`](../references/), not `config/`.

When wiring one in, move it into `config/yaml/` (where the store auto-picks it
up), give it the region-namespace shape, and add a row above describing it.
Marketing campaigns that prove to transfer to Global as login/reward windows
belong in `marketing.yaml` as `holiday-marketing-*` records, not in a new event
type, unless the client needs behaviour that the `holiday` contract cannot
represent.

## `references/announcements/`

Archive of the monthly schedule images Cygames publishes in their
announcements. **Not consumed by the ETL** — they're for the maintainer to
eyeball when updating `config/yaml/banners.yaml` and the other EN overlays.
Naming convention: `YYYY_MM.jpg`, with named variants for special posts
(e.g. `2025_06_extra_banners.jpg`, `2026_04_golshi_week.jpg`). Don't
delete them after a YAML update — having the source-of-truth screenshot
saves a future "where did this date come from?" investigation.

### Sourcing and what they drive

Cygames posts the EN-server "Release Schedule" image to their socials on the
**1st of each month**. Easiest way to grab it is to google the month and pull
it from the Reddit post. This image is the **source of truth for every EN date
and EN localisation** of anything it contains — Legend Races, trainee/support
banners, Champions Meeting cups, story events, etc. — each with an explicit
`HH:MM, DD Mon – HH:MM, DD Mon (UTC)` window.

Workflow (same monthly cadence as the story banners above):

1. Save the image here as `YYYY_MM.jpg` (named variant for special posts).
2. Sleuth on [gametora](https://gametora.com/umamusume) to map each entry to
   its stable id / ordinal.
3. Update the relevant curated YAMLs under `config/` (`banners.yaml`,
   `anniversaries.yaml`, `scenarios.yaml`, `stories.yaml`, …) with the
   EN windows and any official localised names.

## `references/apologems/`

Screenshots of the irregular gifts Cygames drops into the in-game Presents box,
named by date (`DD-MM-YYYY.png`). Contents vary — carats plus assorted items
(Alarm Clocks, Training Boosters, etc.) — under various reasons ("…Giveaway",
maintenance compensation, bug fixes). *"Apologems"* is just the community
nickname for the whole catch-all. **Not consumed directly by the ETL**: a
capture is evidence, not a recurring rule. Once a campaign and its Global reward
are identified, author the confirmed record in `marketing.yaml` instead.

Confirmed partial pattern: some of these track **JP marketing beats** and Global
rebrands them as generic “...Giveaway” presents. The clearest case is numeric
announcement `813`: JP's 15-million-download milestone and Global's Training
Booster Giveaway both grant 1,500 carats. Star Horse 4 (`860`) and Umayuru
(`994`) then preserved their announcement IDs and reward totals across regions.
The JP gaps compress to about 70% on Global across those three anchors.

Use the JP announcement/event tables as a discovery index, then require a
Global announcement or capture before booking income. The archive remains
non-input because the class is heterogeneous: download milestones, media
campaigns, collaborations, and unpredictable one-offs do not share one reward
shape or a safe automatic cadence. Confirmed campaign-shaped records belong in
`marketing.yaml`; unexplained screenshots stay here.

## `config/img/stories/`

Story event banner images, named `story_NN_banner.png` (1-based integer
ordinal, no zero-pad requirement). Unlike the `references/` images these are
**consumed by the ETL** via `extractors/static/stories.py`, which is why they
live under `config/` (pipeline input) rather than `references/` (human-eye
only). `Stories._assign_banners()` date-sorts all story events and pairs them
with these files in ordinal order, then publishes each via `CurrenChan` as
`story-NNN-banner.webp`. When a new story event is added to the game, drop its
banner PNG here — the ordinal drives the stable-key match, so filename order
must match release order. For the sourcing procedure, use
[`TN-0004 — Story banner sourcing`](../trainernet/TN-0004-story-banner-sourcing.md).

## The transport boundary

All network I/O goes through [`UmaClient`](../../horsetrader/transport/uma_client.py):

- `client.get(resource, chrome=False, cache=...)` — strict; raises on
  non-200.
- `client.try_get(resource, ...)` — tolerant; returns `None` on missing /
  404. Negative-caches the sentinel so a known-bad URL doesn't get
  retried inside the TTL.
- `cache=` accepts a fixed `CacheTime`, a `timedelta`, or a resolver called with
  the cached body and its on-disk timestamp. Timestamped detail payloads use
  this last form to return an age-proportional TTL (minimum one day), producing
  natural exponential backoff across refreshes.
- `UmaClientCache` is **internal** — do not read or write it from
  outside the transport module.
- HTTP errors are surfaced as `HttpError(message, status_code)`. Do
  **not** string-match on transport error messages from caller code;
  catch on the type or react to `status_code`.

The Chrome session is lazily created on first JS-rendered fetch and
re-used. A stale-session error transparently triggers re-creation
inside `UmaClient` — callers don't see it.

Chrome's **rendering timezone is pinned to UTC** (`CHROME_TIMEZONE`, applied via
the DevTools `Emulation.setTimezoneOverride` on every new session). Gametora
formats datetimes client-side in the browser's zone, so an unpinned browser bakes
the host machine's zone and DST into the cached HTML. Extractors read rendered
wall-clocks back through `gametora.dates.rendered_instant`. Changing the pin
invalidates every cached Chrome-rendered page that carries a time.

## Banner contents matching

When a `Banner` payload lists pickup trainees / supports, matching to live
entities follows fixed rules. These live in the entity code but the matching
rules are part of the data contract:

- **By master id, exactly.** Each Gametora pickup row's thumbnail names the
  entity outright — `support_card_s_{support_id}` for supports,
  `chara_stand_{chara_id}_{card_id}` for trainees — and the extractor emits
  `(kind, id)`. The model resolves it against each entity's
  `correlations["gametora"]`. No name, costume-descriptor or rarity/type
  matching (the pre-2026-12 page carried only names, which needed slug
  indexes, rerun-by-release-date and welfare exclusion; ids make all of that
  moot).
- **A miss is a warning, not a guess.** An unresolved id is a card or trainee
  not yet ingested; it's skipped with a warning.
- **Global reshuffles override wholesale.** `banners.yaml` `en.contents`
  replaces the resolved JP list (see the `banners.yaml` row above).

Don't loosen these to name matching. Drift in the source data shows up as a
missing match, and that's the signal you want.
