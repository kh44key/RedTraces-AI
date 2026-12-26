"""Network-free checks for the supplemental public publisher archive."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import public_security_news as news


class PublicFeedTests(unittest.TestCase):
    def setUp(self):
        news.STOP.clear()
        self.addCleanup(news.STOP.clear)
        self.handle = "bleepingcomputer.com"
        self.item = {
            "post": {
                "uri": "at://did:plc:example/app.bsky.feed.post/3abcdefghijkl",
                "author": {"did": "did:plc:example", "handle": self.handle},
                "record": {
                    "$type": "app.bsky.feed.post",
                    "createdAt": "2026-01-02T00:00:00Z",
                    "text": "Security advisory about a phishing scam. Contact example@example.org https://example.org",
                },
            }
        }

    def test_only_own_public_posts(self):
        self.assertIsNone(news.parse(dict(self.item,reason={"repost": True}),self.handle))
        self.assertIsNone(news.parse(dict(self.item,reply={"text": "ignored"}),self.handle))
        self.assertIsNone(news.parse(self.item,"eff.org"))
        row = news.parse(self.item,self.handle)
        self.assertNotIn("example.org",row[3])
        self.item["post"]["labels"] = [{"val": "!hide"}]
        self.assertIsNone(news.parse(self.item,self.handle))

    def test_duplicate_and_resume(self):
        with tempfile.TemporaryDirectory() as output, patch.object(news.requests,"Session") as client, \
                patch.object(news,"PUBLISHERS",(self.handle,)), \
                patch.object(sys,"argv",["public_security_news.py",output]):
            response = client.return_value.get.return_value
            response.status_code = 200
            response.json.side_effect = [
                {"feed":[self.item,self.item],"cursor":"next"},
                {"feed":[self.item]},
            ]
            news.main()
            news.main()
            self.assertEqual(client.return_value.get.call_count,2)
            db = sqlite3.connect(Path(output)/"publisher_posts.sqlite3")
            try:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM posts").fetchone()[0],1)
                self.assertEqual(db.execute("SELECT pages,complete FROM progress").fetchone(),(2,1))
            finally:
                db.close()

    def test_stop_on_429(self):
        with tempfile.TemporaryDirectory() as output, patch.object(news.requests,"Session") as client, \
                patch.object(news,"PUBLISHERS",(self.handle,)), \
                patch.object(sys,"argv",["public_security_news.py",output]):
            client.return_value.get.return_value.status_code = 429
            news.main()
            self.assertTrue(news.STOP.is_set())
            self.assertEqual(client.return_value.get.call_count,1)


if __name__=="__main__":
    unittest.main()
