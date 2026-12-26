import unittest
from unittest.mock import patch
import numpy as np
from common import social_review as sr
from ml.auxiliary_trial import prepare_aux, analyze


class AuxTests(unittest.TestCase):
    def test_dataset_exclusions(self):
        def row(text,label=0,agreement=True):
            return dict(text=text,label=label,agreement=agreement)
        a=row("non-sensitive discussion of breakfast")
        b=row("training only security bulletin",1)
        good,counts=prepare_aux([a,b,b,row("duplicate uncertain string",agreement=False),
                                row("conflicting label here"),row("conflicting label here",1)], [a])
        self.assertEqual(good,[b])
        self.assertEqual(counts["duplicates"],1)
        self.assertEqual(counts["conflict"],2)
        self.assertEqual(counts["disagreement"],1)
        self.assertEqual(counts["cross_corpus_overlap"],1)

    def test_metrics_keep_ambiguous_examples(self):
        r=analyze([dict(text="One post"),dict(text="One post!")],np.array([0,1]),np.array([0,0]))
        self.assertEqual(r["wrong_on_conflicts"],1)
        self.assertEqual(r["affected_rows"],2)

    def test_v4_only_runs_with_all_components(self):
        with patch.object(sr,'v4_status',return_value={'available':False}):
            self.assertEqual(sr.classify_review("A long English statement","en",True)["label"],"unavailable")
            self.assertEqual(sr.classify_review("OK","en",True)["label"],"not_evaluated")
        self.assertAlmostEqual(sr.blend_v4(0,0,.5,0),.5)
        self.assertEqual(sr.decide(.53,.53,0),"relevant")
