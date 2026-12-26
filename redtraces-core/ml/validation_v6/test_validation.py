"""Synthetic abstract unit fixtures only. Never used as model examples or reported metrics."""
import unittest
import numpy as np
from scipy.sparse import csr_matrix
from .fresh import verify_rows,paired
from .select import interval,decision,BASE
from .variants import masks
from .tune import grid
from ml.pilot.starter import digest

def data():
    rows=[dict(id=str(i),text='unit '+str(i),content_hash=digest('unit '+str(i)),raw_sha256=digest('unit '+str(i)),source_hash='evaluation',platform='unit',language='en',
               day='2026-03-02',incident='case'+str(i),evaluation_authorized='yes',label_origin='human',split='test',reviewer_a='one',reviewer_b='two',label_a=str(i),label_b=str(i),
               adjudicated_label=str(i),adjudicator='') for i in [0,1]]
    return [dict(r) for r in rows],rows,dict(source_hashes=['prior'],incidents=['prior'],cutoff='2026-03-01')
class TestValidation(unittest.TestCase):
    def test_exact_threshold(self):
        a=np.array([0]*5+[1]*5)
        self.assertFalse(decision(a,np.array([1]+list(a[1:])),a))
        self.assertTrue(decision(a,a,a))
    def test_lost_recall(self):
        a=np.array([0]*11+[1]*9)
        b=a.copy();b[-1]=0
        self.assertFalse(decision(a,b,a))
    def test_full_denominator(self):
        a=np.array([0,1])
        for b in (np.array([0]),np.array([0,2]),np.array([1,np.nan])):
            with self.assertRaises(ValueError):decision(a,b,a)
    def test_valid_panel(self):
        verify_rows(*data())
    def test_no_unapproved_or_weak_data(self):
        for k,v in [('evaluation_authorized','no'),('text','changed'),('language','ur'),('label_origin','auto'),('reviewer_a','TWO'),('adjudicated_label','uncertain'),('label_a','0')]:
            roster,r,h=data();r[1][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):verify_rows(roster,r,h)
    def test_third_reviewer(self):
        roster,r,h=data();r[0].update(label_a='uncertain',adjudicator='one')
        with self.assertRaises(ValueError):verify_rows(roster,r,h)
        r[0]['adjudicator']='third'
        verify_rows(roster,r,h)
    def test_leakage(self):
        for k,v in [('incident','prior'),('day','2025-09-01'),('source_hash','prior'),('platform','telegram')]:
            roster,r,h=data();r[0][k]=roster[0][k]=v
            with self.assertRaises(ValueError):verify_rows(roster,r,h)
    def test_families_and_seeds(self):
        rows=[dict(text=str(i)+' unit',label=j) for i,j in enumerate([1,0,1,1])]
        bank=csr_matrix([[1.,0],[1.,0],[0,1.],[0,1.]])
        a,k=masks(bank,rows)
        self.assertEqual(k,2);self.assertEqual(a['mixed'],[0,1])
        self.assertEqual(a,masks(bank,rows)[0])
        self.assertTrue(all(len(a[str(s)])==3 for s in [42,123,2026]))
    def test_bank_isolation(self):
        x=np.ones((2,4));x[:,2]=0
        a,b=paired(x,[dict(weights=BASE,bank=k) for k in ['original','mixed']],dict(original=np.zeros(2),mixed=np.ones(2)))
        np.testing.assert_allclose(a,[.8,.8]);np.testing.assert_allclose(b,[1.,1.])
        self.assertEqual(x[0,2],0)
        with self.assertRaises(ValueError):paired(x*np.nan,[],{})
    def test_wilson(self):
        a,b=interval(1922,2215)
        self.assertTrue(.85<a<.86 and .88<b<.89)
    def test_grid(self):
        self.assertEqual({(r['lr'],r['batch']*r['accumulate']) for r in grid()},{(i,j) for i in [1e-5,2e-5] for j in [16,32]})
        self.assertTrue(all(r['epochs']==5 and not r['weighted'] for r in grid()))
if __name__=='__main__':unittest.main()
