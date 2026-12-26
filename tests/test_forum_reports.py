"""Offline regression tests only. No records enter the application store."""
from contextlib import closing
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docker" / "collectors"))
import forum_reports as feed

RSS = b"""<rss><channel><item><title>Forum seizure and ransomware reporting</title>
<link>https://krebsonsecurity.com/2025/11/test/</link>
<description>not for storage</description><category>Ransomware</category>
<pubDate>Thu, 13 Nov 2025 12:30:00 +0000</pubDate></item></channel></rss>"""


class PublicReports(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'alerts.db'
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TABLE alerts(id INTEGER PRIMARY KEY,url TEXT UNIQUE,first_seen_utc TEXT,
                page_title TEXT,content_snippet TEXT,matched_keywords TEXT,severity TEXT,score REAL,source TEXT)""")

    def test_overlap_and_repeat(self):
        for tag,n in [('breachforums',1),('raidforums',0),('raidforums',0)]:
            self.assertEqual(feed.poll(self.db,tag,lambda _:RSS),("ok",1,n))
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(feed.summary(db)['reports'],1)
            self.assertEqual(db.execute("select tags from public_forum_reports").fetchone()[0],
                             '["breachforums", "raidforums"]')
            row=db.execute("select * from alerts").fetchone()
            self.assertNotIn('not for storage',str(row))
            self.assertIn("2025-11-13",row[4])

    def test_manual_record_preserved(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("insert into alerts(url,page_title) values(?,?)",
                       ("https://krebsonsecurity.com/2025/11/test/","Existing"))
        self.assertEqual(feed.poll(self.db,'raidforums',lambda _:RSS)[2],0)
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute("select page_title from alerts").fetchall(),[("Existing",)])
            self.assertEqual(feed.summary(db)['reports'],0)

    def test_rejects_invalid_documents(self):
        for data in [b"<!DOCTYPE foo>"+RSS,b"<!ENTITY x>"+RSS,b"<html/>",b"A"*(feed.LIMIT+1)]:
            with self.assertRaises(ValueError):
                list(feed.parse("raidforums",data))
        with self.assertRaises(ValueError):
            feed.poll(self.db,'not-configured')

    def test_metadata_filters(self):
        for a,b in [(b'krebsonsecurity.com',b'krebsonsecurity.com.example.org'),
                    (b'https:',b'http:'),(b'Forum seizure',b'CAPTCHA'),
                    (b'Forum seizure',b'person@example.org'),(b'2025 12',b'2099 12')]:
            self.assertFalse(list(feed.parse('raidforums',RSS.replace(a,b))))

    def test_failure_retains_history(self):
        feed.poll(self.db,'dark-web',lambda _:RSS)
        def fail(_):
            raise TimeoutError("private error")
        self.assertEqual(feed.poll(self.db,'dark-web',fail),('TimeoutError',0,0))
        with closing(sqlite3.connect(self.db)) as db, db:
            s=feed.summary(db)
            self.assertEqual(s['reports'],1)
            self.assertEqual(s['succeeded'],0)
            self.assertIsNotNone(s['checks'][0]['succeeded'])
            self.assertNotIn("private error",str(s))

    def test_release_metadata_only(self):
        key = next(iter(feed.RELEASES))
        html = b"""<!DOCTYPE html><meta property="og:title" content="Forum report">
        <meta property="article:published_time" content="2025-04-02T12:00:00-04:00">
        <body>never store this body</body>"""
        row, = list(feed.parse(key,html))
        self.assertEqual(row['url'],feed.RELEASES[key])
        self.assertEqual(row['published'],'2025-04-02T16:00:00+00:00')
        self.assertNotIn('never store',str(row))
        with self.assertRaises(ValueError):
            list(feed.parse(key,html.replace(b'Forum report',b'Unrelated report')))

    def test_normalization_protects_prior_rows(self):
        feed.poll(self.db,'dark-web',lambda _:RSS)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("insert into alerts(url,score,severity) values('manual',35,'HIGH')")
            db.execute("update alerts set score=35,severity='MEDIUM' where url<>'manual'")
            feed.normalize_public_rows(db)
            self.assertEqual(db.execute("select severity from alerts order by id").fetchall(),[('LOW',),('HIGH',)])
