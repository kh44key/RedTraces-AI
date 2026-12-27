"""Exercise public source eligibility and shared local history identity without network access."""

import hashlib
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from telegram_channel_review import decision
from telegram_history import store
from telegram_member_history import eligible, save_batch


class MemberHistoryTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            name="Example_Channel",
            policy="public-cti-v1",
            posts=20,
            evaluated=20,
            relevant=11,
            qualified=True,
            member_verified=True,
            tracked=True,
            reason="Accepted",
        )

    def test_members_only(self):
        approved = {"example_channel"}
        self.assertEqual(list(eligible([self.row], approved).values()), [0.55])
        self.assertFalse(eligible([self.row], set()))
        for key in ("qualified", "member_verified", "tracked", "policy"):
            self.assertFalse(eligible([{**self.row, key: False}], approved))

    def test_verified_and_new_are_different(self):
        self.assertEqual(decision(self.row, True), "verified")
        item = {**self.row, "joined_now": True}
        self.assertEqual(decision(item, True), "joined")
        with self.assertRaises(ValueError):
            decision(item, False)
        self.assertEqual(decision({**self.row, "member_verified": False}, False), "eligible")
        self.assertEqual(
            decision({**self.row, "qualified": False, "evaluated": 2}, False), "review"
        )
        self.assertEqual(decision({**self.row, "qualified": False}, False), "declined")
        self.assertEqual(
            decision({**self.row, "decisions": [{"label": "unavailable"}]}, False), "model_retry"
        )

    def test_history_uses_existing_post_key_and_rejects_secrets(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        store(db)
        db.execute(
            "CREATE TABLE member_pages(code TEXT PRIMARY KEY,cursor INTEGER,pages INTEGER,read_count INTEGER,saved INTEGER,checked REAL)"
        )
        sid = hashlib.md5(b"sample/8").hexdigest()
        body = "A cybersecurity advisory describes an incident affecting public networks."
        db.execute("INSERT INTO posts(id,body) VALUES(?,?)", (sid, body))
        reply = dict(
            read=3,
            before=5,
            rows=[
                [sid, "2025-01-01", "Security", body],
                ["f" * 32, "2025-01-01", "Security", body + " https://example.invalid/"],
                ["e" * 32, "2025-01-01", "Security", "password=test " + body],
            ],
        )
        self.assertEqual(save_batch(db, "sample", 10, reply), 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 2)
        self.assertNotIn(
            "example.invalid",
            db.execute("SELECT body FROM posts WHERE id=?", ("f" * 32,)).fetchone()[0],
        )
        self.assertEqual(db.execute("SELECT cursor FROM member_pages").fetchone()[0], 5)
        with self.assertRaises(ValueError):
            save_batch(db, "sample", 5, reply)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 2)
