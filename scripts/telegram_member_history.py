"""Resume approved Telegram bulletin history into the same local, deduplicated news store."""

import argparse
import json
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from atlas_snapshot import channel_list
from telegram_channel_review import ROOT, digest, persist, request
from telegram_clean import clean
from telegram_history import store
from telegram_progress import existing

SPOOL = ROOT / "private/telegram-bulletins"


def eligible(records, approved):
    return {
        digest(row["name"].lower()): row["relevant"] / max(1, row["posts"])
        for row in records
        if row.get("policy") == "public-cti-v1"
        and row.get("member_verified")
        and row.get("tracked")
        and row.get("qualified")
        and row["name"].lower() in approved
    }


def save_batch(db, code, before, reply):
    """A repeated reply is harmless after a crash. Move the cursor with the posts."""
    rows = reply["rows"]
    cursor = reply["before"]
    if not 0 <= len(rows) <= reply["read"] <= 100:
        raise ValueError("Unexpected batch size")
    if cursor and before and cursor >= before:
        raise ValueError("Stale history cursor")
    if any(not re.fullmatch("[0-9a-f]{32}", k) for k, day, label, text in rows):
        raise ValueError("Invalid redacted record")
    stamp = datetime.now(timezone.utc).isoformat()
    with db:
        n = db.total_changes
        db.executemany(
            "INSERT OR IGNORE INTO posts(id,day,topic,body,seen) VALUES(?,?,?,?,?)",
            [(k, day, label, body, stamp) for k, day, label, text in rows if (body := clean(text))],
        )
        added = db.total_changes - n
        db.execute(
            """INSERT INTO member_pages(code,cursor,pages,read_count,saved,checked)
            VALUES(?,?,1,?,?,?) ON CONFLICT(code) DO UPDATE SET
            cursor=excluded.cursor,pages=pages+1,read_count=read_count+excluded.read_count,
            saved=saved+excluded.saved,checked=excluded.checked""",
            (code, cursor, reply["read"], added, time.time()),
        )
    return added


def session_online():
    try:
        return request("monitor-summary").get("online") is True
    except (OSError, ValueError):
        return False


def get_page(code, before):
    if not session_online():
        return {"status": "offline"}
    ticket = uuid.uuid4().hex
    persist(
        SPOOL / "request.json", dict(code=code, before=before, ticket=ticket, timestamp=time.time())
    )
    stop = time.time() + 100
    path = SPOOL / "reply.json"
    while time.time() < stop:
        time.sleep(1)
        try:
            result = json.loads(path.read_text())
            if result["ticket"] == ticket:
                return result
        except (OSError, ValueError, KeyError):
            continue
    return {"status": "timeout" if session_online() else "offline"}


def run(directory, goal):
    lock = sqlite3.connect(SPOOL / "worker-lock.sqlite", timeout=1)
    lock.execute("BEGIN EXCLUSIVE")
    db = sqlite3.connect(directory / "telegram_news.sqlite3", timeout=60)
    store(db)
    db.execute("""CREATE TABLE IF NOT EXISTS member_pages(code TEXT PRIMARY KEY,cursor INTEGER,pages INTEGER,
        read_count INTEGER,saved INTEGER,checked REAL)""")
    due = {}
    refresh = 0
    while True:
        if (SPOOL / "halted").exists():
            print("Account paused", flush=True)
            break
        now = time.time()
        pause = db.execute("select v from control where k='pause'").fetchone()
        if pause and pause[0] > now:
            print("Public collection paused", flush=True)
            break
        if now > refresh:
            try:
                allowed = set(channel_list(ROOT / ".env")[0])
                scores = eligible(request("source-assessments"), allowed)
                keys = existing()
                refresh = now + 60
            except Exception as error:
                print("Check deferred", type(error).__name__, flush=True)
                time.sleep(45)
                continue
        total = len(
            keys | {r[0] for r in db.execute("SELECT id FROM posts WHERE length(trim(body))>0")}
        )
        if total >= goal:
            print("Unique goal reached", total, flush=True)
            break
        states = {
            code: (cursor, pages)
            for code, cursor, pages in db.execute("SELECT code,cursor,pages FROM member_pages")
        }
        candidates = [
            c for c in scores if due.get(c, 0) <= now and states.get(c, (None, 0))[0] != 0
        ]
        if not candidates:
            time.sleep(30)
            continue
        code = min(
            candidates, key=lambda c: (states.get(c, (0, 0))[1] / max(scores[c], 0.35), -scores[c])
        )
        before = states.get(code, (0, 0))[0]
        data = get_page(code, before)
        if data["status"] == "ok":
            n = save_batch(db, code, before, data)
            print(
                "before page",
                total,
                "active",
                len(candidates),
                "read",
                data["read"],
                "new to history",
                n,
                flush=True,
            )
        elif data["status"] == "cooldown":
            print("Server cooldown", data["delay"], flush=True)
            time.sleep(data["delay"] + 5)
        elif data["status"] == "halted":
            break
        elif data["status"] == "offline":
            # The connection affects every channel. Never penalize the selected
            # channel or advance its history cursor while the session is down.
            time.sleep(30)
            continue
        else:
            due[code] = now + 600
            print("Page deferred", data["status"], data.get("reason", ""), flush=True)
        time.sleep(1)
    db.close()
    lock.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--goal", type=int, default=50000)
    opts = parser.parse_args()
    run(opts.directory, opts.goal)
