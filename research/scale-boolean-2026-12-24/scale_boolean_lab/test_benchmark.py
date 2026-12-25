import unittest, math, json, sys, hashlib
from pathlib import Path
from unittest.mock import patch
import numpy as np
import benchmark as b
class ScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shapes=b.build(1)
        cls.defs=tuple((x,x.Volume()) for x in cls.shapes)
    def test_normalized_boolean_solids(self):
        for x,v in zip(self.shapes,b.EXACT):
            self.assertTrue(x.isValid());self.assertEqual(len(x.Solids()),1)
            self.assertAlmostEqual(x.Volume(),v,places=10)
    def test_zero_rebuild(self):
        with patch.object(b,'build',side_effect=AssertionError('unexpected rebuild')):
            for k in range(-9,10):
                for d in self.defs:self.assertIs(b.View(d,10.**k).definition,d)
    def test_volume_scaling(self):
        for k in range(-9,10):
            for d,v in zip(self.defs,b.EXACT):
                s=10.**k;self.assertLess(abs(b.View(d,s).volume()/s**3-v)/v,1e-12)
    def test_membership(self):
        p=np.array([[2,2,2],[4,2,2],[9,3,2],[8,3,2],[4,2,.25],[10.5,3,2],[7,5.5,2]])
        for k in range(-9,10):
            for j,d in enumerate(self.defs):
                s=10.**k;np.testing.assert_array_equal(b.View(d,s).contains(p*s),b.analytic(p)[j])
    def test_scale_rejection(self):
        for s in [0,-1,math.inf,-math.inf,math.nan]:
            with self.assertRaises(ValueError):b.View(self.defs[-1],s)
    def test_saved_brep(self):
        p=b.ROOT/'normalized_part.brep'
        x=b.cq.Shape.importBrep(str(p));self.assertTrue(x.isValid());self.assertAlmostEqual(x.Volume(),b.EXACT[-1],places=9)
    def test_benchmark_receipt(self):
        r=json.loads((b.ROOT/'results.json').read_text());self.assertEqual(len(r['rows']),19)
        for row in r['rows']:
            for c in row['cached']:
                self.assertTrue(c['pass_gate']);self.assertTrue(c['shared_definition'])
                self.assertEqual(c['membership_mismatches'],0)
    def test_relative_tessellation(self):
        r=json.loads((b.ROOT/'results.json').read_text());self.assertEqual({x['segments_relative_1pct'] for x in r['rows']},{23})
        for x in r['rows']:
            n=x['segments_absolute_10um'];rad=.8*x['scale']; self.assertLessEqual(2*rad*math.sin(math.pi/(2*n))**2,.01*(1+1e-12))
if __name__=='__main__':unittest.main(verbosity=2)
