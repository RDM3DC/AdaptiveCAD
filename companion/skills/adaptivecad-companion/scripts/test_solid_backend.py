"""Actual OCC solid regression suite; skips only when optional dependency absent."""
import copy
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import cad_runtime as rt
from cad_mcp import Server
from solid_backend import SolidBackend, normalize, solid_gate

HERE=Path(__file__).resolve().parent
BOX={'kind':'box','size_m':[.2,.04,.12]}
CYL={'kind':'cylinder','radius_m':.018,'height_m':.08,'center_m':[.055,0,0]}
ROUNDED={**BOX,'edge_finish':{'kind':'fillet','size_m':.008}}
DEMO={'base':ROUNDED,'operations':[{'operation':'subtract','primitive':CYL}]}

class InputTests(unittest.TestCase):
    def test_invalid_recipe(self):
        for bad in ({'base':{'kind':'sphere'}},{'base':{**BOX,'size_m':[.2,False,.1]}},{'base':{**BOX,'center_m':[0,0,float('nan')]}},{'base':{**BOX,'edge_finish':{'kind':'fillet','size_m':.02}}},{'base':BOX,'operations':[{'operation':'exec','primitive':BOX}]},{'base':BOX,'operations':[{'operation':'union','primitive':BOX}]*9},{'base':BOX,'anchors':[{'id':'../a','position_m':[0,0,0]}]},{'base':BOX,'output_path':'a'},{'base':BOX,'mesh_tolerance_m':.000001}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):normalize(bad)
    def test_normalized_recipe_idempotent(self):
        old=copy.deepcopy(DEMO); n=normalize(DEMO); self.assertEqual(normalize(n),n);self.assertEqual(DEMO,old)
    def test_solid_disabled(self):
        s=Server(rt.Runtime()); s.initialized=True
        tools=s.handle({'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']
        self.assertEqual(len(tools),8);self.assertNotIn('inspect_solid',[t['name'] for t in tools])
        with self.assertRaisesRegex(ValueError,'not enabled'):s.call('inspect_solid',{'recipe':DEMO})

@unittest.skipUnless(importlib.util.find_spec('cadquery') and importlib.util.find_spec('OCP'),'optional CAD backend not installed')
class SolidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.b=SolidBackend(rt.Runtime())
    def report(self,recipe):
        q=self.b.build(recipe)[3]
        self.assertTrue(q['solid']['valid']);self.assertEqual(q['solid']['solids'],1)
        for key in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces'):self.assertEqual(q['mesh'][key],0)
        self.assertLessEqual(q['mesh_relative_volume_error'],.02);return q
    def test_box_exact_volume_bounds(self):
        q=self.report({'base':BOX});self.assertAlmostEqual(q['solid']['volume_m3'],.2*.04*.12,places=13);np.testing.assert_allclose(q['solid']['bounds_m'],[[-.1,-.02,-.06],[.1,.02,.06]],atol=1e-9)
    def test_cylinder_all_axes(self):
        for i,a in enumerate('xyz'):
            q=self.report({'base':{**CYL,'axis':a}});self.assertAlmostEqual(q['solid']['volume_m3'],math.pi*.018**2*.08,places=12)
            spans=np.diff(q['solid']['bounds_m'],axis=0)[0]; self.assertAlmostEqual(spans[i],.08,places=9)
    def test_through_hole_analytic(self):
        q=self.report({'base':BOX,'operations':[{'operation':'subtract','primitive':CYL}]});self.assertAlmostEqual(q['solid']['volume_m3'],.2*.04*.12-math.pi*.018**2*.04,places=12);self.assertLess(q['history'][1]['volume_delta_m3'],0)
    def test_union_analytic(self):
        q=self.report({'base':BOX,'operations':[{'operation':'union','primitive':{**BOX,'center_m':[.1,0,0]}}]}); self.assertAlmostEqual(q['solid']['volume_m3'],.3*.04*.12,places=12)
    def test_intersection_analytic(self):
        q=self.report({'base':BOX,'operations':[{'operation':'intersect','primitive':{**BOX,'center_m':[.1,0,0]}}]}); self.assertAlmostEqual(q['solid']['volume_m3'],.1*.04*.12,places=12)
    def test_internal_cavity(self):
        q=self.report({'base':BOX,'operations':[{'operation':'subtract','primitive':{'kind':'box','size_m':[.08,.02,.06]}}]});self.assertAlmostEqual(q['solid']['volume_m3'],.2*.04*.12-.08*.02*.06,places=12)
    def test_fillet_and_chamfer(self):
        for kind in ('fillet','chamfer'):
            q=self.report({'base':{**BOX,'edge_finish':{'kind':kind,'size_m':.008}}}); self.assertLess(q['solid']['volume_m3'],.2*.04*.12);self.assertGreater(q['solid']['faces'],6)
    def test_filleted_hole_and_reconstruction(self):
        a=self.report(DEMO);b=self.report(a['recipe']);self.assertEqual(a['geometry_sha256'],b['geometry_sha256']);self.assertEqual(a['recipe_sha256'],b['recipe_sha256']);self.assertLess(a['mesh_relative_volume_error'],.001)
    def test_empty_and_disconnected_rejected(self):
        for op,p in [('subtract',BOX),('intersect',{**BOX,'center_m':[1,0,0]}),('union',{**BOX,'center_m':[1,0,0]}),('subtract',{'kind':'box','size_m':[.04,.1,.2]})]:
            with self.subTest(op=op,p=p),self.assertRaisesRegex(ValueError,'one valid solid'):self.b.build({'base':BOX,'operations':[{'operation':op,'primitive':p}]})
    def test_anchors_only_metadata(self):
        a=self.report(DEMO);b=self.report({**DEMO,'anchors':[{'id':'mount','position_m':[.055,.02,0]}]});self.assertEqual(a['geometry_sha256'],b['geometry_sha256']);self.assertNotEqual(a['recipe_sha256'],b['recipe_sha256']);self.assertEqual(b['anchors'][0]['id'],'mount')
        with self.assertRaisesRegex(ValueError,'duplicate anchor'):normalize({**DEMO,'anchors':b['anchors']*2})
    def test_step_obj_stl_readback(self):
        with tempfile.TemporaryDirectory() as d:
            b=SolidBackend(rt.Runtime(d));q=b.export(DEMO,['obj','stl','step']);p=Path(q['output_directory'])
            self.assertTrue(q['validation']['step']['valid_solid']);self.assertTrue(q['validation']['obj']['indices_exact']);self.assertLess(q['validation']['stl']['max_corner_error_mm'],.05)
            for n,entry in q['files'].items():self.assertEqual(rt.sha((p/n).read_bytes()),entry['sha256'])
            self.assertEqual(rt.sha((p/'report.json').read_bytes()),q['report_sha256']);self.assertEqual(b.export(DEMO,['obj'])['geometry_sha256'],q['geometry_sha256']);self.assertEqual(len(list(Path(d).iterdir())),2)
    def test_export_guards_and_budget(self):
        with self.assertRaisesRegex(ValueError,'exports disabled'):self.b.export(DEMO,['obj'])
        with tempfile.TemporaryDirectory() as d:
            b=SolidBackend(rt.Runtime(d))
            for formats in ([],['../bad'],['obj','obj'],[{}]):
                with self.assertRaises(ValueError):b.export(DEMO,formats)
            b.runtime.jobs=rt.MAX_JOBS
            with self.assertRaisesRegex(ValueError,'limit'):b.export(DEMO,['step'])
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_read_only_discovery(self):
        s=Server(self.b.runtime,solid=self.b);s.initialized=True
        names=[t['name'] for t in s.handle({'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']]
        self.assertEqual(len(names),10);self.assertIn('inspect_solid',names);self.assertNotIn('export_solid',names)
    def test_mcp_actual_protocol_and_export(self):
        with tempfile.TemporaryDirectory() as d:
            messages=[{'id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18'}},{'method':'notifications/initialized'},{'id':2,'method':'tools/list'},{'id':3,'method':'tools/call','params':{'name':'solid_capabilities','arguments':{}}},{'id':4,'method':'tools/call','params':{'name':'export_solid','arguments':{'recipe':DEMO,'formats':['step','obj']}}},{'id':5,'method':'tools/call','params':{'name':'inspect_solid','arguments':{'recipe':{'base':BOX,'operations':[{'operation':'subtract','primitive':BOX}]}}}}]
            p=subprocess.run([sys.executable,str(HERE/'cad_mcp.py'),'--workspace',d,'--enable-solid'],input=''.join(json.dumps({'jsonrpc':'2.0',**m})+'\n' for m in messages),capture_output=True,text=True,timeout=90)
            self.assertEqual(p.returncode,0,p.stderr);r=[json.loads(x)['result'] for x in p.stdout.splitlines()];self.assertEqual(r[0]['serverInfo']['version'],'1.6.2');self.assertEqual(len(r[1]['tools']),14);self.assertFalse(r[2]['isError']);self.assertFalse(r[3]['isError']);self.assertTrue(r[4]['isError']);self.assertTrue(json.loads(r[3]['content'][0]['text'])['validation']['step']['valid_solid'])

if __name__=='__main__':unittest.main()
