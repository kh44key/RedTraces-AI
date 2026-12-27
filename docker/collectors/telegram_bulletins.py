"""Pass a single redacted history page to the desktop reader on explicit request.

Only previously qualified, verified public broadcasts are eligible. No HTTP endpoint
is exposed. No credentials, handles, raw posts or user data enter the spool.
"""

import asyncio
import hashlib
import json
import math
import os
import time
from pathlib import Path

from telegram_decisions import allowed_handles
from telethon.errors import FloodWaitError, PeerFloodError
from telethon.tl.types import PeerChannel

SPOOL = Path("/opt/telegram-bulletins")


def cooldown():
    try:
        return max(0, math.ceil(float((SPOOL / "cooldown").read_text()) - time.time()))
    except FileNotFoundError:
        return 0
    except (ValueError, OSError):
        return 60


def pause(seconds):
    if SPOOL.is_dir():
        until = time.time() + max(cooldown(), seconds + 10)
        (SPOOL / "cooldown").write_text(str(until))


def approved(connection, code):
    handles = allowed_handles(os.getenv("REDTRACES_TELEGRAM_CHANNELS", ""))
    handle = next((h for h in handles if hashlib.sha256(h.encode()).hexdigest() == code), None)
    if not handle:
        return None
    conn = connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """SELECT c.channel_id, a.result FROM watched_channels c
          JOIN source_assessments a ON lower(c.handle)=a.handle WHERE a.handle=%s""",
            (handle,),
        )
        rows = cur.fetchall()
    finally:
        cur.close()
        conn.close()
    for channel_id, raw in rows:
        data = json.loads(raw) if isinstance(raw, str) else raw
        if (
            str(channel_id).isdigit()
            and data.get("policy") == "public-cti-v1"
            and data.get("qualified")
            and data.get("member_verified")
            and data.get("tracked")
        ):
            return handle, int(channel_id)
    return None


def sanitize(messages, handle, before):
    from security_topics import topic
    from telegram_clean import clean

    rows = []
    last = before
    for msg in messages:
        if not msg.id or msg.id < 1 or (last and msg.id >= last):
            raise ValueError("Non-decreasing cursor")
        last = msg.id
        if getattr(msg, "noforwards", False) or not msg.raw_text or not msg.date:
            continue
        text = clean(msg.raw_text)
        label = topic(text) if text else None
        if not label:
            continue
        # Same public channel + post identity as the preview and SQL counters.
        key = hashlib.md5(f"{handle}/{msg.id}".encode()).hexdigest()
        rows.append([key, msg.date.date().isoformat(), label, text])
    return dict(status="ok", rows=rows, read=len(messages), before=last if messages else 0)


async def page(req, session, connection, cache):
    selected = approved(connection, req["code"])
    if selected is None:
        return dict(status="ineligible")
    handle, channel_id = selected
    before = req["before"]
    if type(before) is not int or before < 0:
        raise ValueError("Invalid cursor")
    entry = cache.get(channel_id)
    if entry is None or time.monotonic() - entry[0] > 120:
        entity = await session.get_entity(PeerChannel(channel_id))
        cache[channel_id] = (time.monotonic(), entity)
    else:
        entity = entry[1]
    if (
        not entity.broadcast
        or entity.id != channel_id
        or (entity.username or "").lower() != handle
        or entity.left
        or getattr(entity, "noforwards", False)
        or getattr(entity, "restricted", False)
    ):
        return dict(status="ineligible")
    msgs = await session.get_messages(entity, limit=100, offset_id=before)
    return sanitize(msgs, handle, before)


async def serve(get_session, connection):
    cache = {}
    last = None
    while True:
        await asyncio.sleep(1)
        try:
            path = SPOOL / "request.json"
            session = get_session()
            if not path.is_file() or session is None:
                continue
            req = json.loads(path.read_text())
            if req["ticket"] == last or abs(time.time() - req["timestamp"]) > 120:
                continue
            if (SPOOL / "halted").exists():
                reply = dict(status="halted")
            elif cooldown():
                reply = dict(status="cooldown", delay=cooldown())
            else:
                try:
                    reply = await asyncio.wait_for(
                        page(req, session, connection, cache), timeout=45
                    )
                except FloodWaitError as e:
                    pause(e.seconds)
                    reply = dict(status="cooldown", delay=cooldown())
                except PeerFloodError:
                    (SPOOL / "halted").touch()
                    reply = dict(status="halted")
                except Exception as error:
                    reply = dict(status="error", reason=type(error).__name__)
            reply["ticket"] = req["ticket"]
            tmp = SPOOL / "reply.tmp"
            tmp.write_text(json.dumps(reply))
            tmp.replace(SPOOL / "reply.json")
            last = req["ticket"]
            await asyncio.sleep(5)
        except (ValueError, KeyError, OSError, TypeError):
            await asyncio.sleep(10)
