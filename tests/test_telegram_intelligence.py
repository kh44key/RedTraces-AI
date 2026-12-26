import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'docker' / 'collectors'))
from telegram_intelligence import relevant, extract

class IntelligenceTests(unittest.TestCase):
    def test_relevance(self):
        self.assertTrue(relevant('Ransomware campaign exploits CVE-2026-12345'))
        self.assertFalse(relevant('Happy birthday, lunch tomorrow?'))
    def test_observables(self):
        values=extract('Malware: hxxps://test[.]example/path. IP 203.0.113.9 not 999.999.999.999 CVE-2026-12345')
        self.assertEqual(values['URL'], ['https://test.example/path'])
        self.assertEqual(values['Domain'], ['test.example'])
        self.assertEqual(values['IPv4'], ['203.0.113.9'])
        self.assertEqual(values['CVE'], ['CVE-2026-12345'])

if __name__=='__main__': unittest.main()
