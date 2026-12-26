"""Unit tests use only abstract deterministic fixtures, never pilot messages."""
import unittest,tempfile,importlib.util
from pathlib import Path
import numpy as np
from .cohort import families,markers
from .evaluate import vote,metrics,binary
from .kit_run import adapter

class Guards(unittest.TestCase):
    def test_coverage(self):
        y=np.array([1,0,1,0])
        for a in (np.array([1,0]),np.array([1,0,-1,0]),np.array([1,np.nan,0,0])):
            with self.assertRaises(ValueError):metrics(y,a,y)

    def test_goal_boundary(self):
        y=np.array([0]*10+[1]*10)
        ref=y.copy();ref[[0,1,10]]=1-ref[[0,1,10]]
        exactly=y.copy();exactly[[0,1]]=1
        self.assertFalse(metrics(y,exactly,ref)['strict_above_90'])
        self.assertTrue(metrics(y,y,ref)['all_targets'])
        z=y.copy();z[10]=0
        self.assertFalse(metrics(y,z,ref)['both_errors_reduced'])
        z[11]=0
        self.assertFalse(metrics(y,z,ref)['recall_pass'])

    def test_threat_recall(self):
        y=np.array([0]*20+[1]*10)
        ref=y.copy();pred=y.copy();pred[-1]=0
        m=metrics(y,pred,ref)
        self.assertTrue(m['strict_above_90'])
        self.assertFalse(m['recall_pass'])

    def test_tie(self):
        a=np.array([[1,0,1,0,1,0]]*2+[[1,1,1,1,0,0],[0,0,1,0,0,1]])
        np.testing.assert_array_equal(vote(a,np.array([0,1,0,1])),[0,1,1,0])
        with self.assertRaises(ValueError):vote(a[:,:5],np.ones(4))

    def test_join(self):
        rows=[dict(id='b',prediction='0'),dict(id='a',prediction='1')]
        np.testing.assert_array_equal(binary(rows,['a','b']),[1,0])
        with self.assertRaises(ValueError):binary(rows,['a','c'])
        with self.assertRaises(ValueError):binary([rows[0]]*2,['a','b'])

    def test_groups(self):
        f,_=families(['first record','second CVE-2024-31222','another CVE-2024-31222','different'],['doc1','doc1',None,None])
        self.assertEqual(len(set(f)),2)
        self.assertEqual(f[0],f[2])

    def test_template(self):
        f,_=families(['one two three four five six seven eight item','one two three four five six seven eight another','unrelated material'])
        self.assertEqual(f[0],f[1]);self.assertNotEqual(f[0],f[2])

    def test_adapter_fail_closed(self):
        with self.assertRaises(ValueError):adapter('unrecognised version')

if __name__=='__main__':unittest.main()
