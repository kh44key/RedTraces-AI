"""Exercise the real PostgreSQL schema and handlers under an outer rollback."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import patch
import uuid

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker
from api import main
from common.db import engine
from common.models import AptUser, DarkWebClaim


async def rejected(call, status):
    try:
        await call
    except HTTPException as e:
        assert e.status_code == status, e.status_code
    else:
        raise AssertionError("Expected rejection")


async def check():
    async with engine.connect() as conn:
        outer = await conn.begin()
        try:
            factory = async_sessionmaker(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
            actors = [AptUser(username="qa"+uuid.uuid4().hex, password_hash="disabled", active=False, role=role)
                      for role in ("analyst", "reviewer", "reviewer")]
            async with factory() as db:
                db.add_all(actors)
                await db.commit()
            with patch.object(main, "AsyncSessionFactory", factory):
                async def create(refs):
                    payload = main.DarkWebClaimCreateRequest(claim_summary="Rollback only test record",
                        source_reference="https://first.invalid/item", source_name="Fixture",
                        observed_at=datetime.now(timezone.utc), provenance_notes="Offline QA rollback",
                        corroboration_references=refs)
                    item = await main.create_darkweb_claim(payload,actors[0])
                    return uuid.UUID(item["id"]),item["independent_corroboration_count"]
                a,count = await create(["https://www.first.invalid/another"])
                assert count == 0
                b,count = await create(["https://second.invalid/a","https://second.invalid/b"])
                assert count == 1
                def review(key,outcome):
                    return main.review_darkweb_claim(key,main.DarkWebClaimReviewRequest(
                        note="Examined references in QA",outcome=outcome),actors[1])
                await rejected(review(a,"corroborated"),422)
                assert (await review(a,"inconclusive"))["review_status"] == "reviewed"
                await rejected(review(a,"inconclusive"),409)
                await review(b,"corroborated")
                family = "qa"+uuid.uuid4().hex
                def label(key,split,who=2):
                    return main.label_darkweb_claim_independently(key,main.DarkWebBenchmarkLabelRequest(
                        independent_label="inconclusive", independent_label_source="https://third.invalid/qa",
                        case_family=family if key==a else " "+family.upper()+" ", evaluation_split=split),actors[who])
                await rejected(label(a,"test",1),403)
                await label(a,"test")
                await rejected(label(b,"development"),409)
                await rejected(label(a,"test"),409)
        finally:
            await outer.rollback()
        async with factory() as db:
            assert await db.get(DarkWebClaim,a) is None and await db.get(DarkWebClaim,b) is None
    await engine.dispose()
    print("PASS claim review, independent labels, frozen split and rollback")


if __name__ == "__main__":
    asyncio.run(check())
