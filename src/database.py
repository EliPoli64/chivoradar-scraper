import os
from urllib.parse import quote_plus, unquote

from beanie import init_beanie
from pymongo import AsyncMongoClient
from pymongo.errors import ServerSelectionTimeoutError
from src.models import Evento, TierPrecio, Venue
from dotenv import load_dotenv

load_dotenv()


def _encode_userinfo(uri: str) -> str:
    """Percent-encode raw credentials in a MongoDB URI.

    DocumentDB passwords commonly contain characters such as `@`, `:`, `/` or
    `?` that break URI parsing. Encoding is idempotent, so already-escaped
    credentials still work.
    """
    scheme, sep, rest = uri.partition("://")
    if not sep:
        return uri
    at = rest.rfind("@")
    if at == -1:
        return uri

    userinfo, hostpart = rest[:at], rest[at + 1 :]
    user, colon, password = userinfo.partition(":")
    user = quote_plus(unquote(user))
    if colon:
        userinfo = f"{user}:{quote_plus(unquote(password))}"
    else:
        userinfo = user
    return f"{scheme}://{userinfo}@{hostpart}"


def _build_conn_string() -> str:
    """Build the connection string.

    Credentials can either be embedded in `CONN_STRING` or supplied raw via
    `DB_USERNAME` / `DB_PASSWORD`, in which case they are encoded for you.
    """
    uri = os.getenv("CONN_STRING") or "mongodb://localhost:27017"
    username = os.getenv("DB_USERNAME")
    password = os.getenv("DB_PASSWORD")

    if username is not None:
        scheme, sep, rest = uri.partition("://")
        if sep:
            rest = rest.rsplit("@", 1)[-1]
            credentials = quote_plus(username)
            if password is not None:
                credentials += f":{quote_plus(password)}"
            uri = f"{scheme}://{credentials}@{rest}"

    return _encode_userinfo(uri)


connString = _build_conn_string()
dbName = os.getenv("DB_NAME") or "chivoradar"

_client: AsyncMongoClient | None = None


async def connectDb() -> AsyncMongoClient:
    """Connect to MongoDB / Azure DocumentDB and initialize Beanie.

    Raises on failure so misconfiguration (TLS, auth, wrong host) is caught at
    startup instead of surfacing as confusing errors on the first query.
    """
    global _client
    if _client is not None:
        return _client

    client = AsyncMongoClient(connString, appname="chivoradar-scraper")
    try:
        await client.admin.command("ping")
    except ServerSelectionTimeoutError as e:
        await client.close()
        raise RuntimeError(
            "Could not reach the database. Check that the host/port are correct and "
            "that this machine can reach the endpoint. Azure endpoints using Private "
            "Link resolve to private IPs and are only reachable from the VNet (or via "
            "VPN/ExpressRoute); enable public access or run from inside the VNet."
        ) from e
    except Exception:
        await client.close()
        raise

    db = client[dbName]
    await init_beanie(
        database=db,
        document_models=[Evento, TierPrecio, Venue],
    )
    await _create_indexes()

    _client = client
    print(f"Connected to database: {db.name}")
    return client


async def closeDb() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


async def _create_indexes() -> None:
    # Index creation is best-effort: DocumentDB supports these index types, but
    # a failure (e.g. a legacy duplicate `link` value) should not abort startup.
    try:
        eventosCol = Evento.get_pymongo_collection()
        await eventosCol.create_index([("createdAt", -1)], name="createdAt_desc")
        await eventosCol.create_index(
            [("ubicacion", 1), ("createdAt", -1)],
            name="ubicacion_createdAt",
        )
        # Makes the upsertEvento() upsert race-safe; keyed by `link`.
        await eventosCol.create_index(
            [("link", 1)],
            unique=True,
            name="link_unique",
        )
    except Exception as e:
        print("No se pudieron crear los índices de eventos:", e)

    try:
        tiersCol = TierPrecio.get_pymongo_collection()
        await tiersCol.create_index([("evento", 1)], name="evento")
    except Exception as e:
        print("No se pudieron crear los índices de tiers:", e)

    try:
        venuesCol = Venue.get_pymongo_collection()
        await venuesCol.create_index([("nombre", 1)], name="nombre")
    except Exception as e:
        print("No se pudieron crear los índices de venues:", e)
