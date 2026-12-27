"""No live provider calls. Exercise configuration, scoring, failures and privacy."""

import os
import ipaddress
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch

from common import ioc_providers as p
from common.ioc_reputation import latest_signals, lookup, validate_observable
from common.ioc_auto_enrichment import candidates, reusable

IP = "8.8.8.8"


class ProviderTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        p._waits.clear()
        self.addCleanup(p._waits.clear)

    def test_cloud_reports_minimal(self):
        os.environ.update(
            VIRUSTOTAL_API_KEY="vt-test-value", ABUSEIPDB_API_KEY="abuse-test-value"
        )

        def get(url, **kwargs):
            self.assertFalse(kwargs["allow_redirects"])
            if "abuseipdb.com" in url:
                self.assertEqual(kwargs["headers"]["Key"], "abuse-test-value")
                self.assertEqual(
                    kwargs["params"], {"ipAddress": IP, "maxAgeInDays": 90}
                )
                data = {
                    "ipAddress": IP,
                    "abuseConfidenceScore": 80,
                    "totalReports": 7,
                    "comments": ["no"],
                }
            else:
                self.assertEqual(kwargs["headers"]["x-apikey"], "vt-test-value")
                data = {
                    "type": "ip_address",
                    "id": IP,
                    "attributes": {
                        "last_analysis_stats": {"malicious": 4, "undetected": 11},
                        "owner": "no",
                    },
                }
            result = Mock(status_code=200)
            result.json.return_value = {"data": data}
            return result

        with patch.object(p.requests, "get", side_effect=get) as calls:
            result = lookup("ip", IP)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(result["triage_score"], 80)
        for field in ("test-value", "comments", "owner"):
            self.assertNotIn(field, str(result))

    def test_otx_and_route_context(self):
        os.environ.update(IOC_PUBLIC_CONTEXT_ENABLED="true")

        def get(url, **kwargs):
            r = Mock(status_code=200)
            if "ripe.net" in url:
                r.json.return_value = {
                    "data": {"prefix": "8.8.8.0/24", "asns": [15169]}
                }
            else:
                r.json.return_value = {
                    "indicator": IP,
                    "pulse_info": {"count": 65, "pulses": ["secret"]},
                }
            return r

        with (
            patch.object(p.requests, "get", side_effect=get),
            patch.object(
                p,
                "download_drop",
                return_value=([], datetime.now(timezone.utc), "credit"),
            ),
        ):
            response = lookup("ip", IP)
        self.assertEqual(
            sum(row["status"] == "received" for row in response["providers"]), 3
        )
        self.assertIsNone(response["triage_score"])
        self.assertNotIn("secret", str(response))

    def test_private_and_invalid_inputs(self):
        for address in (
            "127.0.0.1",
            "192.168.1.2",
            "224.0.0.251",
            "::1",
            "ff02::1",
            "169.254.169.254",
            "10.2.3.4",
            "::ffff:192.168.1.1",
        ):
            with self.assertRaises(ValueError):
                validate_observable("ip", address)
        for url in (
            "http://user@host.com",
            "http://example.com/?token=1",
            "http://a.local",
            "http://10.0.0.1",
            "http://[::1]/",
        ):
            with self.assertRaises(ValueError):
                validate_observable("url", url)

    def test_rate_limit_cooldown_and_unauthorized(self):
        os.environ.update(ABUSEIPDB_API_KEY="fixture", VIRUSTOTAL_API_KEY="fixture")
        with patch.object(
            p.requests,
            "get",
            side_effect=[
                Mock(status_code=429, headers={"Retry-After": "123"}),
                Mock(status_code=401),
            ],
        ) as calls:
            self.assertEqual(p.query("VirusTotal", IP)["status"], "rate_limited")
            self.assertEqual(p.query("VirusTotal", IP)["status"], "cooldown")
            self.assertEqual(
                p.query("AbuseIPDB", IP)["status"], "authorization_required"
            )
        self.assertEqual(calls.call_count, 2)

    def test_unrelated_or_incomplete_reports(self):
        with self.assertRaises(ValueError):
            p.parse(
                "AlienVault OTX",
                {"indicator": "1.1.1.1", "pulse_info": {"count": 2}},
                IP,
            )
        with self.assertRaises(ValueError):
            p.parse("RIPEstat", {"data": {"prefix": "1.1.1.0/24", "asns": [123]}}, IP)
        with self.assertRaises(ValueError):
            p.parse(
                "AbuseIPDB",
                {"data": {"ipAddress": IP, "abuseConfidenceScore": 101}},
                IP,
            )
        with patch.object(p.requests, "get", return_value=Mock(status_code=302)):
            self.assertEqual(p.query("VirusTotal", IP)["status"], "unavailable")

    def test_dated_feed_is_not_a_live_positive(self):
        os.environ.update(IOC_PUBLIC_CONTEXT_ENABLED="true")
        stamp = datetime.now(timezone.utc) - timedelta(days=4)
        with (
            patch.object(p, "download_drop", return_value=([ipaddress.ip_network(IP)], stamp, "test")),
            patch.object(p.requests, "get", return_value=Mock(status_code=503)),
        ):
            r = lookup("ip", IP)
        self.assertEqual(r["providers"][-1]["status"], "stale_snapshot")
        self.assertIsNone(r["triage_score"])

    def test_known_ip_candidates_only(self):
        os.environ.update(OTX_API_KEY="test-only")
        metadata = {"iocs": {"IPv4": [IP, "10.0.0.1"], "URL": ["https://example.org"]}}
        self.assertEqual(
            list(candidates("telegram", "https://t.me/public_feed/20", metadata)),
            [("ip", IP)],
        )
        for platform, url, m in (
            ("telegram", None, metadata),
            ("darkweb", None, metadata),
            ("reddit", None, dict(metadata, synthetic=True)),
            ("telegram", "https://t.me/c/12/3", metadata),
        ):
            self.assertEqual(list(candidates(platform, url, m)), [])

    def test_secret_paths_and_ports(self):
        for path in ("+abc", "%2Babc", "joinchat/a", "api/webhooks/123", "invite/join"):
            with self.assertRaises(ValueError):
                validate_observable("url", "https://example.org/" + path)
        for port in ("", "0", "70000", "a"):
            with self.assertRaises(ValueError):
                validate_observable("url", "https://example.org:" + port)

    def test_identity_mismatch(self):
        with self.assertRaises(ValueError):
            p.parse("GreyNoise", {"ip":"1.1.1.1", "classification":"malicious"}, IP)
        with self.assertRaises(ValueError):
            p.parse("URLhaus", {"url":"https://example.com/", "query_status":"ok"}, "https://example.org/")

    def test_local_only(self):
        os.environ.update(IOC_PUBLIC_CONTEXT_ENABLED="true", ABUSEIPDB_API_KEY="key")
        stamp = datetime.now(timezone.utc)
        with patch.object(p, "download_drop", return_value=([ipaddress.ip_network(IP)], stamp, "test")), patch.object(p, "send") as outbound:
            r = lookup("ip", IP, local_only=True)
        outbound.assert_not_called()
        self.assertEqual(r["triage_score"], 40)
        self.assertTrue(reusable(r, 300, ["Spamhaus DROP"]))
        self.assertFalse(reusable(r, 300, ["AlienVault OTX","Spamhaus DROP"]))
        r["providers"][-1]["status"] = "stale_snapshot"
        self.assertFalse(reusable(r, 3650, ["Spamhaus DROP"]))
        r["providers"][1]["status"] = "received"
        self.assertFalse(reusable(r, 150, ["Spamhaus DROP"]))

    def test_autourl_restricted_to_root(self):
        os.environ.update(IOC_AUTO_URLS_ENABLED="true", URLHAUS_AUTH_KEY="key")
        urls = ["https://example.org/", "https://example.org/news"]
        self.assertEqual(list(candidates("reddit",None,{"iocs":{"urls":urls}})),[("url",urls[0])])

    def test_latest_evidence_by_provider(self):
        now = datetime.now(timezone.utc)
        def row(name, status, **evidence):
            return Mock(observable=IP,created_at=now,result={"providers":[
                {"provider":name, "status":status, "evidence":evidence}]})
        local = row("Spamhaus DROP","received",listed=True,feed_date=now.isoformat())
        obsolete = row("Spamhaus DROP","received",listed=True,feed_date=(now-timedelta(days=3)).isoformat())
        vt = row("VirusTotal","received",malicious=3)
        self.assertEqual(len(latest_signals([local,vt],now)[IP]), 2)
        self.assertEqual(len(latest_signals([obsolete,vt],now)[IP]), 1)
        self.assertEqual(latest_signals([row("VirusTotal","no_record"),vt],now)[IP], [])
        self.assertEqual(len(latest_signals([row("VirusTotal","manual_only"),vt],now)[IP]), 1)

    def test_config_change_and_cache(self):
        cfg = {
            "providers": [
                {"provider": "VirusTotal", "status": "received"},
                {"provider": "AbuseIPDB", "status": "not_configured"},
            ]
        }
        self.assertTrue(reusable(cfg, 1234, ["VirusTotal"]))
        self.assertFalse(reusable(cfg, 1234, ["VirusTotal", "AbuseIPDB"]))
        self.assertFalse(reusable(cfg, 86400, ["VirusTotal"]))
