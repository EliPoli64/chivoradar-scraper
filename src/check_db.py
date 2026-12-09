"""Connectivity smoke test for MongoDB / Azure DocumentDB.

Runs the same operations the scraper relies on (ObjectId round-trip, find,
upsert with $setOnInsert, index creation, delete) against a throwaway
collection, so a DocumentDB endpoint can be validated before scraping.

Usage:
    python -m src.check_db
"""

import asyncio
from datetime import datetime, timezone

from bson import ObjectId

from src.database import closeDb, connectDb, dbName

PROBE_COLLECTION = "__connection_check"


async def main() -> None:
    client = await connectDb()
    try:
        hello = await client.admin.command("hello")
        print(f"maxWireVersion: {hello.get('maxWireVersion')}")
        print(f"Database: {dbName}")

        col = client[dbName][PROBE_COLLECTION]
        await col.drop()
        await col.create_index([("createdAt", -1)])

        ref = ObjectId()
        inserted = await col.insert_one(
            {
                "link": "https://example.com/probe",
                "ref": ref,
                "createdAt": datetime.now(timezone.utc),
            }
        )
        found = await col.find_one({"ref": ref})
        assert found is not None, "find_one returned nothing"
        assert found["_id"] == inserted.inserted_id, "ObjectId round-trip failed"
        print("insert/find: ok")

        createdAt = found["createdAt"]
        result = await col.update_one(
            {"link": "https://example.com/probe"},
            {
                "$set": {"titulo": "probe"},
                "$setOnInsert": {"createdAt": datetime.now(timezone.utc)},
            },
            upsert=True,
        )
        assert result.matched_count == 1, "upsert did not match existing document"
        found = await col.find_one({"_id": inserted.inserted_id})
        assert found["createdAt"] == createdAt, "$setOnInsert overwrote createdAt"
        assert found["titulo"] == "probe", "$set was not applied"
        print("upsert/$setOnInsert: ok")

        deleted = await col.delete_many({})
        assert deleted.deleted_count >= 1, "delete_many removed nothing"
        print("delete: ok")

        await col.drop()
        print("Connection check passed.")
    finally:
        await closeDb()


if __name__ == "__main__":
    asyncio.run(main())
