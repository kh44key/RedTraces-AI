import os
import unittest
from unittest.mock import Mock, patch

from common.ioc_reputation import lookup, validate_observable


class ReputationTests(unittest.TestCase):
    def test_private_ip_and_onion_rejected(self):
        for kind, value in [('ip', '127.0.0.1'), ('url', 'http://secret.onion/')]:
            with self.assertRaises(ValueError):
                validate_observable(kind, value)

    def test_missing_keys_do_not_imply_safety(self):
        with patch.dict(os.environ, {}, clear=True):
            result = lookup('url', 'https://example.com/')
        self.assertIsNone(result['triage_score'])
        self.assertTrue(all(x['status'] == 'not_configured' for x in result['providers']))

    @patch('common.ioc_reputation.requests.post')
    def test_urlhaus_positive_is_triage_not_certainty(self, request):
        response = Mock(status_code=200, ok=True)
        response.json.return_value = {'query_status': 'ok', 'url_status': 'offline'}
        request.return_value = response
        with patch.dict(os.environ, {'URLHAUS_AUTH_KEY': 'test'}, clear=True):
            result = lookup('url', 'https://example.com/')
        self.assertEqual(result['triage_score'], 40)
        self.assertIn('not a probability', result['score_policy'])

    @patch('common.ioc_reputation.requests.get')
    def test_rate_limit_is_not_a_clean_result(self, request):
        request.return_value = Mock(status_code=429, ok=False)
        with patch.dict(os.environ, {'GREYNOISE_API_KEY': 'test'}, clear=True):
            result = lookup('ip', '8.8.8.8')
        self.assertEqual(result['providers'][0]['status'], 'rate_limited')
        self.assertIsNone(result['triage_score'])
