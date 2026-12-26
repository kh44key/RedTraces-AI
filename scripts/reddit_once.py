"""Single bounded poll using the existing Reddit ingestion and spam filters."""
import asyncio
import json
import logging
import os
import re

import praw
from sqlalchemy import select, func
from collectors import reddit_collector as collector


async def history():
    model = collector.CollectedMessage
    async with collector.AsyncSessionFactory() as db:
        scope = model.platform == "reddit"
        count = await db.scalar(select(func.count()).select_from(model).where(scope))
        ids = await db.scalars(select(model.metadata_["reddit_id"].astext).where(scope))
        return count, {value for value in ids if value}


async def once():
    # Logs from HTTP clients can contain response text or account details.
    logging.disable(logging.CRITICAL)
    targets = collector.configured_subreddits()
    if not targets or not all(re.fullmatch(r"[a-zA-Z0-9_]{2,21}", name) for name in targets):
        raise ValueError("Invalid or empty REDDIT_SUBREDDITS")
    before, seen = await history()
    result = dict(client=praw.__version__, targets=len(targets), existing=before, checked=0,
                  fetched=0, matching=0, inserted=0)
    keys = ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT")
    missing = [key for key in keys if not os.environ.get(key, "").strip()]
    if missing:
        print(json.dumps(dict(result, status="missing_configuration", missing=missing)))
        return 2

    keywords = collector.cti_keywords()
    try:
        with praw.Reddit(client_id=os.environ[keys[0]], client_secret=os.environ[keys[1]],
                         user_agent=os.environ[keys[2]], check_for_async=False,
                         check_for_updates=False, timeout=20) as client:
            if not client.read_only:
                raise RuntimeError("Only application-only access is expected")
            for name in targets:
                items = await asyncio.to_thread(collector.fetch_items, client, name)
                result["checked"] += 1
                result["fetched"] += len(items)
                matching = [item for item in items if collector.matches_cti_keywords((item.raw_text,), keywords)]
                result["matching"] += len(matching)
                await collector.insert_new_items(matching, seen)
    except Exception as exc:
        result.update(status="stopped", error=type(exc).__name__,
                      http=getattr(getattr(exc, "response", None), "status_code", None))
    else:
        result["status"] = "completed"
    after, _ = await history()
    result.update(inserted=after-before, total=after)
    print(json.dumps(result))
    return 0 if result["status"] == "completed" else 1


async def main():
    try:
        return await once()
    finally:
        await collector.engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except Exception as exc:
        print(json.dumps(dict(status="startup_failed", error=type(exc).__name__)))
        raise SystemExit(1)
