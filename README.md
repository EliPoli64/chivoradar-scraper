# Chivo Radar - Event Scraper  
This repository implements a web scraper that checks many of the top Costa Rican ticketing websites for new and upcoming concerts and events, taking their basic information (such as their ticket tiers, location via a geocoding API, time of opening) and executes an upsert operation in MongoDB.

## Database

The scraper talks to any MongoDB-wire-compatible database, including **Azure DocumentDB**. Configure it with environment variables (see `.env.example`):

| Variable | Description | Default |
| --- | --- | --- |
| `CONN_STRING` | MongoDB connection string | `mongodb://localhost:27017` |
| `DB_NAME` | Database name | `chivoradar` |
| `DB_USERNAME` | Optional username; overrides any user in `CONN_STRING` | — |
| `DB_PASSWORD` | Optional raw password; encoded automatically | — |
| `GEOCODING_API_KEY` | Geocoding API key | — |

If `DB_USERNAME`/`DB_PASSWORD` are set, credentials embedded in `CONN_STRING` are replaced and the raw values are percent-encoded for you. Credentials already embedded in `CONN_STRING` are also encoded automatically, so characters like `@`, `:`, `/` or `?` in a password no longer need manual escaping.

### Connecting to DocumentDB

DocumentDB requires authentication (SCRAM) and TLS, so credentials must be part of the connection string. Local `documentdb-local` uses a self-signed certificate:

```bash
docker compose up -d documentdb
# or, without compose:
docker run -dt --name documentdb \
  -p 127.0.0.1:10260:10260 \
  -e USERNAME='<USERNAME>' \
  -e PASSWORD='<PASSWORD>' \
  ghcr.io/documentdb/documentdb/documentdb-local:latest
```

```dotenv
CONN_STRING=mongodb://<USERNAME>:<PASSWORD>@localhost:10260/?tls=true&tlsAllowInvalidCertificates=true
DB_NAME=chivoradar
```

The compose file defaults to `chivoradar` / `chivoradar`; override with `DOCUMENTDB_USERNAME` / `DOCUMENTDB_PASSWORD`.

For a hosted/Azure endpoint use its host and drop `tlsAllowInvalidCertificates` (`?tls=true`). Keep `DB_NAME` in sync with the database you intend to use; it is applied on top of the connection string.

### Troubleshooting: connection timeout

`ServerSelectionTimeoutError` / `NetworkTimeout` means TCP never reached the server — it is not an auth or URI problem. Common causes:

- The endpoint uses **Private Link**: its hostname resolves to a `*.privatelink.*` CNAME and a private IP, reachable only from the Azure VNet (via VPN/ExpressRoute, or by running the scraper inside the VNet). Check with `dig +short <host>`.
- The cluster firewall does not allow your source IP.
- The cluster is paused/not provisioned, or the host/port is wrong.

Validate connectivity before debugging the app:

```bash
python -c "import socket; socket.create_connection(('<host>', 10260), timeout=10)"
```


### Validating a connection

Before running a scrape, verify the endpoint and the operations the scraper depends on (ObjectId round-trip, upsert with `$setOnInsert`, index creation, delete):

```bash
python -m src.check_db
```

This only uses a throwaway `__connection_check` collection; it does not touch real data.

### Notes

- `src/database.py` creates the indexes used by the scraper at startup: `eventos` (`createdAt`, `ubicacion` + `createdAt`, unique `link`), `tiersPrecio.evento`, and `venues.nombre`.
- Existing MongoDB data does not need to be migrated — re-running the scrapers repopulates the new database (`createdAt` is set on first insert).
- `$setOnInsert` keeps `createdAt` stable across re-scrapes.

## Current Site Progress:

### eTicket.net  
Mostly implemented.  

### SpecialTicket.net
Mostly implemented.  

### StarTicket.net
WIP  

### TicketShow.cr
Implementation planned, not yet started.  

### EventCR.com
Implementation planned, not yet started.  
