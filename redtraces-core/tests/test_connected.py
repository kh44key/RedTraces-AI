"""Offline fixtures, excluded from the benchmark and collection stores."""
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from collectors.publisher_feeds import prepare
from common import social_review
from ml.score_field import evaluate


class ConnectedTests(unittest.TestCase):
    def test_abstain_or_decide(self):
        for p,expected in ((.12,"low_relevance"),(.5,"manual_review"),(.89,"relevant")):
            self.assertEqual(social_review.decide(p,.51,.19),expected)
        with self.assertRaises(ValueError):
            social_review.decide(float("nan"),.51,.19)

    def test_no_review_without_models_or_language(self):
        with patch.object(social_review,"review_status",return_value={"available":False}):
            self.assertEqual(social_review.classify_review("An English example only","en")["label"],"unavailable")
            self.assertEqual(social_review.classify_review("Another example","ru")["label"],"not_evaluated")

    def test_restricted_rows_are_blocked(self):
        with self.assertRaisesRegex(ValueError,"Restricted platform"):
            evaluate([{"platform":"Telegram"}],[],[],{})

    def test_rss_provenance_duplicates_and_partial(self):
        item=b"<item><title>Public advisory update</title><link>https://msrc.microsoft.com/update-guide/vulnerability/CVE-2025-12345</link><pubDate>Tue, 10 Jan 2023 08:00:00 -0800</pubDate></item>"
        start=b"<rss><channel>"+item*2+item.replace(b"msrc.microsoft.com",b"untrusted.invalid")
        body=start+b"</channel></rss>"
        approved=prepare("msrc",body)
        self.assertEqual(len(approved),1)
        self.assertFalse(approved[0]["metadata_"]["training_eligible"])
        self.assertFalse(approved[0]["metadata_"]["partial_snapshot"])
        with self.assertRaises(ET.ParseError):
            prepare("msrc",start+b"<item>")
        partial=prepare("msrc",start+b"<item>",True)
        self.assertTrue(partial[0]["metadata_"]["partial_snapshot"])
        self.assertEqual(approved[0]["id"],partial[0]["id"])

    def test_reject_document_type(self):
        with self.assertRaises(ValueError):
            prepare("cert",b'<!DOCTYPE rss><rss/>')
