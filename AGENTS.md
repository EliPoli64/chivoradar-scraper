# AGENTS.md

Guidance for AI coding agents working in this repository.

## What this is

`chivoradar-scraper` scrapes Costa Rican ticketing sites for upcoming events, normalizes them,
and upserts them into MongoDB / Azure Cosmos DB (Mongo wire protocol) via Beanie. It runs daily
from GitHub Actions (`.github/workflows/scrapeDaily.yml`, 06:00 UTC) and can be run manually.

Sites currently implemented:

| Parser | Site | Entry point |
| --- | --- | --- |
| `src/parsers/eTicket.py` | eticket.cr | `fetchEticket()` |
| `src/parsers/starTicket.py` | starticket.cr | `fetchStarTicket()` |
| `src/parsers/specialTicket.py` | specialticket.net | `fetchSpecialTicket()` |

`src/main.py` calls all three and is the CLI entry point.

## Golden rules

- **Never run the scrapers, `src.check_db`, or anything that writes to the database against the
  configured remote DB without explicit permission.** The checked-in `.env` points at a production
  Azure Cosmos DB. Extractors can be validated offline (see "Verifying without the DB").
- Never commit `.env` or credentials. `.env.example` is the template.
- Keep the existing style: Spanish `camelCase` names for domain functions/variables, English
  docstrings/comments, 4-space indentation, no formatter/linter is configured.
- Parsers must degrade gracefully: a failed render/detail fetch should fall back to embedded
  structured data (JSON-LD / API teaser) instead of dropping the event or storing garbage.

## Setup and commands

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # then fill CONN_STRING / DB_NAME / GEOCODING_API_KEY

python -m src.main            # full scrape (writes to DB)
python -m src.check_db        # connectivity + upsert/index smoke test (writes probe collection)
python -m compileall -q src   # syntax check
.venv/bin/python -c "import src.main"   # import check
```

eTicket requires Chrome + Selenium (the workflow installs `browser-actions/setup-chrome`).
CI uses Python 3.12; the local venv may be newer.

## Architecture

```
src/main.py            orchestrates fetchSpecialTicket + fetchEticket + fetchStarTicket
src/models.py          Beanie documents: Evento, TierPrecio, Venue
src/database.py        AsyncMongoClient + Beanie init; best-effort index creation
src/events.py          upsertEvento(): upsert by `link`, createdAt via $setOnInsert
src/venues.py          searchAndUpsertVenue(): find/create venue, optional lat/lng, geocode fallback
src/parsers/categorias.py  category heuristic (inferirCategoria) + transport/parking exclusion
src/parsers/geocoding.py   OpenCage geocoding (requires GEOCODING_API_KEY)
src/parsers/texto.py   shared helpers: htmlATexto(), componerDireccion(), direccionDesdeEvento()
```

Important behaviors:

- `Evento` identity is the canonical `link`. `upsertEvento()` does `$set` on content and
  `$setOnInsert` on `createdAt`, so re-scrapes update content without changing first-seen time.
- `TierPrecio` rows are deleted and re-inserted per event on every scrape.
- Venues are matched by exact name (case-insensitive). Missing coordinates are geocoded only on
  creation; `searchAndUpsertVenue(nombre, direccion, latitud=..., longitud=...)` can supply
  authoritative coordinates (eTicket does this from JSON-LD).
- `direccion` on `Venue` is the full address. Use `direccionDesdeEvento()` / `componerDireccion()`
  rather than naive `", ".join(...)`; sites often repeat city/region/country inside `streetAddress`.

## Per-site scraping notes (ground truth)

These details were verified against the live sites and are easy to regress.

### eticket.cr
- Server-rendered ASP.NET (`masinformacion.aspx?idevento=...`). Every event page embeds a
  `schema.org/Event` JSON-LD with `name`, `startDate`, `image`, full `location` (address + `geo`)
  and `offers[]` (zone = `offers[].name`, tier = `offers[].description`).
- The real description is under `#contenedor_principal` in the block headed
  `"Información adicional del espectáculo"` (next sibling `div.font14`). The JSON-LD `description`
  is only a short summary. Many events genuinely have no additional-info block.
- Prices in `#infoPrecios` are populated by JavaScript, so Selenium is required for the DOM tier
  extraction (`precioTipoBoleto` popover gives base price + service fee). Fall back to JSON-LD offers.
- Do not use the generic `div.font16` selector for descriptions or venue text — it matches
  `"Día del Evento"` and price labels.

### starticket.cr
- Homepage JSON-LD contains all listed events, but **descriptions are truncated with `"..."`**.
  The full description is on the event page (`/e/<slug>/<id>`) in `.markdown-description`.
- Use the bare domain for event URLs (`https://starticket.cr/e/...`). `www.starticket.cr/e/...`
  returns 404; `www.starticket.cr/es` 302-redirects to the bare root.
- Live tiers come from `https://secure.starticket.cr/checkout/<event_id>/tickets`
  (the endpoint used by the in-page `<ticket-selector>`), with JSON-LD `offers` as fallback.
- Requires a browser-like `User-Agent`; Cloudflare may block datacenter IPs.
- Use the full fetched description for `inferirCategoria`, but **not** for `esEventoExcluido`:
  legitimate events mention parking ("parqueo") in their descriptions and would be dropped.
  The title-based check catches all transport/parking events.

### specialticket.net
- The site is a React SPA; its public API is authoritative:
  - `https://stsapi.specialticket.net/event/OtherEvents`
  - `https://stsapi.specialticket.net/event/UpcomingEvents`
  - `https://stsapi.specialticket.net/event/EventDetail?id=<id>&withSeatZones=true`
- `EventDetail` returns `eventDetail` (the "Acerca de" text), `eventRelevantInfo` (shown as
  "Información relevante") and `terms`. Store the description as `eventDetail` + `eventRelevantInfo`;
  terms/conditions are not part of the description.
- Currency: `currency === 1` means CRC, anything else USD (matches the site's own analytics code).
- Seat zones: one tier per zone at the minimum positive price; `serviceFee` becomes `cargo`.
- Only a handful of events are exposed at a time; Costa Rica upcoming events are often empty.

## Verifying without the DB

There is no test suite. To validate extraction safely:

1. Fetch the live page with `httpx`/`curl` and run the pure helpers (`extraerEventoJsonLd`,
   `extraerDescripcionEticket`, `extraerDescripcionPagina`, `direccionDesdeEvento`, ...).
2. To exercise the full async loops without writing to the DB, monkeypatch the module-level
   persistence functions inside a throwaway script:

```python
from src.parsers import eTicket as E

async def noop(*a, **k): return None
async def fake_venue(nombre, direccion=None, **kw): ...
async def fake_upsert(**kw): return object_with_id, True

E.connectDb = noop
E.searchAndUpsertVenue = fake_venue
E.upsertEvento = fake_upsert
E.TierPrecio = FakeTiers   # needs .find(...).delete() and async .insert()
```

`connectDb()` caches the client in a module global; call `closeDb()` if a test needs to reset it.

## Adding a scraper

1. Create `src/parsers/<site>.py` exposing `async def fetch<Site>() -> tuple[list[Evento], list[TierPrecio]]`.
2. Prefer the site's structured data (JSON-LD / JSON API) over rendered DOM; only use Selenium when
   prices or content are client-rendered.
3. Normalize into the existing models: don't add fields without updating `src/models.py`, indexes,
   and the downstream app.
4. Reuse `src/parsers/texto.py`, `inferirCategoria`/`esEventoExcluido`, `upsertEvento`, and
   `searchAndUpsertVenue`. Canonicalize `link` (strip tracking query strings) before upsert.
5. Wire it into `src/main.py` and add a note to the README progress table.
6. Validate against live pages before touching the database.

## Gotchas

- `dateparser` is locale-sensitive; prefer ISO dates from JSON-LD/API and keep timezone handling
  consistent (this repo stores naive local Costa Rica time).
- Price strings come as `¢85.000`, `$250.00`, `6.000,50`; use `extraerPrecios()` instead of
  ad-hoc float parsing.
- HTTP 403/`Cloudflare` pages must be detected (check the parsed title/JSON-LD, not just status).
- Index creation is intentionally best-effort; don't make startup fail because an index already
  exists or DocumentDB rejects a type.
- `README.md` documents DB connection/troubleshooting; keep it in sync when env vars or commands
  change.
