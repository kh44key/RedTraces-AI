"""Enrich public IPs in collected records. No original messages are sent."""

import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from common.db import AsyncSessionFactory
from common.ioc_providers import active, configuration, enabled
from common.ioc_reputation import lookup, validate_observable
from common.models import CollectedMessage, IocLookupHistory

LOGGER = logging.getLogger(__name__)
_LOCK = asyncio.Lock()


def interval_seconds():
    try:
        return max(180, int(os.getenv("IOC_AUTO_ENRICH_INTERVAL_SECONDS", "14400")))
    except ValueError:
        return 14400


def candidates(platform, source_url, metadata):
    if platform not in (
        "telegram",
        "reddit",
        "autodiscovery",
        "x",
        "instagram",
        "facebook",
    ):
        return
    if platform == "telegram" and not re.fullmatch(
        r"https?://t\.me/[a-zA-Z0-9_]{5,32}/[0-9]+/?", source_url or ""
    ):
        return
    if not isinstance(metadata, dict) or any(
        metadata.get(k)
        for k in ("redacted", "private", "synthetic", "cve_id", "confidential")
    ):
        return
    iocs = metadata.get("iocs")
    if not isinstance(iocs, dict):
        return
    for field, kind in (
        ("ipv4", "ip"),
        ("ipv6", "ip"),
        ("IPv4", "ip"),
        ("IPv6", "ip"),
        ("urls", "url"),
        ("URL", "url"),
    ):
        if kind == "url" and not enabled("IOC_AUTO_URLS_ENABLED"):
            continue
        for raw in iocs.get(field, []) if isinstance(iocs.get(field), list) else []:
            if not isinstance(raw, str):
                continue
            try:
                value = validate_observable(kind, raw)
            except ValueError:
                continue
            if kind == "url" and urlsplit(value).path not in ("", "/"):
                continue
            if active(kind, value):
                yield kind, value


def reusable(result, age, names):
    if age < 0 or age >= 86400 or not names:
        return False
    statuses = {p.get("provider"): p.get("status") for p in result.get("providers", [])}
    # Do not expose cached results from providers outside the current request.
    skipped = {"disabled", "not_configured", "unsupported", "manual_only"}
    if any(name not in names and status not in skipped for name, status in statuses.items()):
        return False
    # A new configuration should not be blocked by an earlier missing-key record.
    if any(
        statuses.get(k) is None or statuses[k] in skipped
        for k in names
    ):
        return False
    return all(
        age < {"received": 86400, "no_record": 86400, "stale_snapshot": 3600}.get(statuses[k], 900)
        for k in names
    )


async def enrich_one(kind, value, automatic=False, local_only=False):
    value = validate_observable(kind, value)
    if automatic:
        if kind == "ip" and not enabled("IOC_AUTO_EXTERNAL_IPS"):
            local_only = True
        if kind == "url" and (
            not enabled("IOC_AUTO_URLS_ENABLED") or urlsplit(value).path not in ("", "/")
        ):
            raise ValueError("Automatic URL lookups require opt-in and a root path")
    allowed = active(kind, value)
    if local_only:
        allowed = [n for n in allowed if n == "Spamhaus DROP"]
    if not allowed:
        return lookup(kind, value, local_only)
    scope = "drop_only" if local_only else "providers"
    async with _LOCK:
        async with AsyncSessionFactory() as db:
            now = datetime.now(timezone.utc)
            latest = await db.scalar(
                select(IocLookupHistory)
                .where(
                    IocLookupHistory.observable_type == kind,
                    IocLookupHistory.observable == value,
                    func.coalesce(IocLookupHistory.result["scope"].astext, "providers") == scope,
                    IocLookupHistory.created_at >= now - timedelta(days=1),
                )
                .order_by(IocLookupHistory.created_at.desc())
                .limit(1)
            )
            if latest and reusable(
                latest.result,
                (now - latest.created_at).total_seconds(),
                allowed,
            ):
                return {**latest.result, "cached": True, "history_id": str(latest.id)}
        result = await asyncio.to_thread(lookup, kind, value, local_only)
        result["scope"] = scope
        result["trigger"] = "automatic" if automatic else "manual"
        if active(kind, value):
            async with AsyncSessionFactory() as db:
                row = IocLookupHistory(
                    observable_type=kind, observable=value, result=result
                )
                db.add(row)
                await db.flush()
                history_id = str(row.id)
                await db.commit()
                return {**result, "history_id": history_id, "cached": False}
        return result


async def public_candidates():
    iocs = CollectedMessage.metadata_["iocs"]
    fields = []
    if any(r["kind"] == "ip" and r["access"] in ("public", "configured")
           and (r["local"] or enabled("IOC_AUTO_EXTERNAL_IPS")) for r in configuration()):
        fields.extend(("ipv4", "IPv4", "ipv6", "IPv6"))
    if enabled("IOC_AUTO_URLS_ENABLED") and active("url", ""):
        fields.extend(("urls", "URL"))
    if not fields:
        return []
    # Query only metadata, never message text, ordered deterministically for resumption.
    async with AsyncSessionFactory() as db:
        rows = (
            await db.execute(
                select(
                    CollectedMessage.platform,
                    CollectedMessage.url,
                    CollectedMessage.metadata_,
                )
                .where(
                    CollectedMessage.platform != "darkweb",
                    # The extractor emits empty arrays for missing IOC kinds.
                    or_(*(iocs[field][0].astext.is_not(None) for field in fields)),
                )
                .order_by(CollectedMessage.collected_at.desc(), CollectedMessage.id)
                .limit(10000)
            )
        ).all()
    return list(dict.fromkeys(c for row in rows for c in candidates(*row)))


async def automatic_enrichment_loop():
    if not enabled("IOC_AUTO_ENRICH_ENABLED"):
        return
    previous = None
    while True:
        try:
            if any(
                item["access"] in ("public", "configured") for item in configuration()
            ):
                queue = await public_candidates()
                if previous in queue:
                    start = queue.index(previous) + 1
                    queue = queue[start:] + queue[:start]
                for kind, value in queue:
                    local_only = kind == "ip" and not enabled("IOC_AUTO_EXTERNAL_IPS")
                    if local_only and "Spamhaus DROP" not in active(kind, value):
                        continue
                    previous = (kind, value)
                    result = await enrich_one(kind, value, True, local_only)
                    if not result.get("cached"):
                        break
        except asyncio.CancelledError:
            raise
        except Exception as error:
            LOGGER.warning("Enrichment cycle deferred (%s)", type(error).__name__)
        await asyncio.sleep(interval_seconds())
