import hashlib
from pathlib import Path
import sqlite3,sys,tempfile,unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from telegram_bot_reader import record
from telegram_history import clean,store,request
from telegram_progress import stats
from public_broadcasts import parse
from security_topics import TERMS,topic
from telegram_progress import keyword_summary
from unittest.mock import patch

class TestBroadcasts(unittest.TestCase):
    def setUp(self):
        self.body="A cybersecurity advisory reports a phishing campaign affecting public agencies."
        self.post=dict(chat=dict(username='Sample_News',type='channel'),message_id=72,date=1700000000,text=self.body)
        self.allowed={'sample_news'}

    def test_bot_public_only(self):
        self.assertIsNone(record({'message':self.post},self.allowed))
        self.assertIsNone(record({'channel_post':self.post},set()))
        for override in (dict(has_protected_content=True),dict(forward_origin={'type':'user'}),
                         dict(chat=dict(username='Sample_News',type='private'))):
            self.assertIsNone(record({'channel_post':{**self.post,**override}},self.allowed))

    def test_history_and_bot_share_id(self):
        html=f"""<div class="tgme_widget_message" data-post="sample_news/72">
            <time datetime="2026-01-01T10:00:00Z"></time><div class="tgme_widget_message_text">{self.body}</div>
            </div><a class="tme_messages_more" href="/s/sample_news?before=64"></a>"""
        key=record({'channel_post':self.post},self.allowed)[0]
        items,cursor=parse(html,'sample_news')
        self.assertIn(key,items)
        self.assertEqual(cursor,64)
        self.assertEqual(parse(html,'another_channel'),({},None))

    def test_no_sensitive_content(self):
        self.assertFalse(clean(self.body+' password: sensitive'))
        self.assertFalse(clean(self.body+' stealer logs'))
        value=clean(self.body+' https://example.org @sample_user')
        self.assertNotIn('example.org',value)
        self.assertNotIn('@sample_user',value)

    def test_rate_limit_and_redirect(self):
        session=Mock()
        response=session.get.return_value.__enter__=Mock()
        response.return_value.status_code=429
        response.return_value.headers={'Retry-After':'7200'}
        session.get.return_value.__exit__=Mock(return_value=False)
        self.assertEqual(request(session,'sample_news',None),('paused',7200,{}))
        self.assertFalse(session.get.call_args.kwargs['allow_redirects'])
        response.return_value.status_code=302
        self.assertEqual(request(session,'sample_news',None),('unavailable',None,{}))

    def test_history_overlap(self):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            db=sqlite3.connect(folder/'telegram_news.sqlite3')
            store(db)
            row=record({'channel_post':self.post},self.allowed)
            with db:
                for _ in range(2):db.execute('insert or ignore into posts values(?,?,?,?,?)',row)
            db.close()
            totals=stats(folder,{row[0],'other'})
            self.assertEqual([totals[k] for k in ('database','history','overlap','extra','telegram')],[2,1,1,0,2])

    def test_keyword_scope_and_boundaries(self):
        self.assertEqual(len(TERMS),103)
        for word,pattern in TERMS:
            self.assertRegex(word,pattern)
        self.assertEqual(topic("Air University publishes an advisory"),"Regional")
        self.assertEqual(topic("Update from NADRA"),"Regional")
        self.assertEqual(topic("#cyber_security and cybercrime"),"Intelligence")
        self.assertIsNone(topic("More news at https://example.org/malware"))
        self.assertIsNone(topic("robotic paper, an apt example for kids"))

    def test_keyword_counts_per_unique_post(self):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            db=sqlite3.connect(folder/'telegram_news.sqlite3')
            store(db)
            db.execute("insert into posts values ('a','','','malware','')")
            db.commit()
            db.close()
            with patch("telegram_progress.stored_topics",return_value=[("a","Malware malware"),("b","malware and phishing")]):
                totals,seen=keyword_summary(folder,{})
                self.assertEqual((totals["malware"],totals["phishing"],seen),(2,1,2))
