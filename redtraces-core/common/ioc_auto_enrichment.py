"""Bounded enrichment of public observables; no collection payload is submitted."""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import select
from common.db import AsyncSessionFactory
from common.ioc_reputation import lookup, validate_observable
from common.models import CollectedMessage, IocLookupHistory

LOGGER = logging.getLogger(__name__)

async def automatic_enrichment_loop() -> None:
    if os.getenv('IOC_AUTO_ENRICH_ENABLED', 'false').lower() not in ('true', '1', 'yes'):
        return
    interval = max(180, int(os.getenv('IOC_AUTO_ENRICH_INTERVAL_SECONDS', '14400')))
    page = 0
    while True:
        try:
            keys = bool(os.getenv('GREYNOISE_API_KEY') or os.getenv('URLHAUS_AUTH_KEY') or os.getenv('IPQS_API_KEY'))
            if keys:
                async with AsyncSessionFactory() as session:
                    rows = list((await session.scalars(select(CollectedMessage).where(CollectedMessage.platform != 'darkweb').order_by(CollectedMessage.collected_at.desc()).offset(page * 250).limit(250))).all())
                    page = page + 1 if rows else 0
                    candidate = None
                    for row in rows:
                        iocs = (row.metadata_ or {}).get('iocs', {})
                        if not isinstance(iocs, dict):
                            continue
                        for field, kind in [('ipv4', 'ip'), ('urls', 'url')]:
                            if kind == 'ip' and not os.getenv('GREYNOISE_API_KEY'):
                                continue
                            if kind == 'url' and not (os.getenv('URLHAUS_AUTH_KEY') or os.getenv('IPQS_API_KEY')):
                                continue
                            for value in iocs.get(field, []) if isinstance(iocs.get(field), list) else []:
                                if not isinstance(value, str):
                                    continue
                                try:
                                    value = validate_observable(kind, value)
                                    # URLs may contain identifiers or tokens: require separate opt-in,
                                    # and never send query strings or fragments automatically.
                                    if kind == 'url' and (os.getenv('IOC_AUTO_URLS_ENABLED', 'false').lower() not in ('true', '1', 'yes') or urlsplit(value).query or urlsplit(value).fragment):
                                        continue
                                except ValueError:
                                    continue
                                latest = await session.scalar(select(IocLookupHistory.id).where(IocLookupHistory.observable_type == kind, IocLookupHistory.observable == value, IocLookupHistory.created_at >= datetime.now(timezone.utc)-timedelta(hours=24)).limit(1))
                                if latest is None:
                                    candidate = (kind, value)
                                    break
                            if candidate: break
                        if candidate: break
                    if candidate:
                        # Re-scan this page next cycle so multiple observables are not skipped.
                        page = max(0, page - 1)
                        result = await asyncio.to_thread(lookup, *candidate)
                        result['trigger'] = 'automatic'
                        session.add(IocLookupHistory(observable_type=candidate[0], observable=candidate[1], result=result))
                        await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception('Automatic IOC enrichment cycle failed')
        await asyncio.sleep(interval)
