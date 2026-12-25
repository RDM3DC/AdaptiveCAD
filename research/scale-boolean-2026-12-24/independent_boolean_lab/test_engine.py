import unittest, json
from pathlib import Path
from dataclasses import replace
import numpy as np
import cadquery as cq
from engine import Engine, Params, fresh, contains
from benchmark import signature, classify, bounds
ROOT=Path(__file__).parent
class Tests(unittest.TestCase):
    def test_initial(self):
        sh,st=Engine().evaluate(Params());self.assertTrue(sh.isValid());self.assertEqual(st['booleans'],5)
    def test_same(self):
        e=Engine();a,_=e.evaluate(Params());b,s=e.evaluate(Params());self.assertIs(a,b);self.assertEqual(s['booleans'],0);self.assertEqual(s['primitive_builds'],0)
    def test_clip(self):
        e=Engine();e.evaluate(Params());_,s=e.evaluate(Params(clip=.8));self.assertEqual(s['rebuilt'],['clip','final'])
    def test_single_cutter(self):
        e=Engine();e.evaluate(Params());_,s=e.evaluate(Params(c2=2.));self.assertEqual(s['rebuilt'],['c2','cutters','cut','final'])
    def test_body(self):
        e=Engine();e.evaluate(Params());_,s=e.evaluate(Params(b=1.4));self.assertEqual(s['rebuilt'],['b','body','cut','final'])
    def test_rollback(self):
        e=Engine();a,_=e.evaluate(Params());e.evaluate(Params(c1=1.5));b,s=e.rollback(Params());self.assertIs(a,b);self.assertEqual(s['booleans'],0)
    def test_failed_transaction(self):
        e=Engine();e.evaluate(Params());active=e.active;fp=e.fingerprint()
        with self.assertRaises(ValueError):e.evaluate(Params(a=.05,b=.05,c0=12,c1=12,c2=12,clip=.05))
        self.assertIs(active,e.active);self.assertEqual(fp,e.fingerprint())
    def test_bad_params(self):
        for x in [0,-1,float('inf'),float('nan'),13]:
            with self.assertRaises(ValueError):Params(c1=x)
    def test_lru(self):
        e=Engine(2);e.evaluate(Params());e.evaluate(Params(clip=.8));e.evaluate(Params(clip=1.2));_,s=e.evaluate(Params());self.assertEqual(s['booleans'],1);self.assertLessEqual(s['entries'],22)
    def test_topology_change(self):
        e=Engine();base,_=e.evaluate(Params());changed,_=e.evaluate(Params(c2=4.));self.assertNotEqual(signature(base),signature(changed));self.assertEqual(signature(changed),signature(fresh(Params(c2=4.))[0]))
    def test_analytic_membership(self):
        p=Params(c0=1.6,c1=2.5,b=.8,clip=.8);sh,_=fresh(p);q=np.random.default_rng(71).uniform([-2,-2,-2],[12,8,6],(1000,3));self.assertTrue(np.array_equal(contains(p,q),classify(sh,q)))
    def test_step_roundtrip(self):
        for name,p in json.loads((ROOT/'recipe_examples.json').read_text()).items():
            sh,_=fresh(Params(**p));re=cq.importers.importStep(str(ROOT/(name+'.step'))).val();self.assertTrue(re.isValid());self.assertAlmostEqual(sh.Volume(),re.Volume(),places=7);self.assertEqual(len(sh.Solids()),len(re.Solids()));self.assertLess(np.max(abs(bounds(sh)-bounds(re))),1e-6)
    def test_brep_roundtrip(self):
        for name,p in json.loads((ROOT/'recipe_examples.json').read_text()).items():
            sh,_=fresh(Params(**p));re=cq.Shape.importBrep(str(ROOT/(name+'.brep')));self.assertTrue(re.isValid());self.assertAlmostEqual(sh.Volume(),re.Volume(),places=9);self.assertEqual(signature(sh),signature(re))
if __name__=='__main__':unittest.main()
