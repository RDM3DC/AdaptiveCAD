import copy,importlib.util,json,math,subprocess,sys,tempfile,unittest
from pathlib import Path
import cad_runtime as rt
import advanced_modeling as a
from cad_mcp import Server
C={'kind':'circle','radius_m':.005}
P={'kind':'polygon','points_m':[[.005,0],[.01,0],[.01,.02],[.005,.02]]}
ARC={'kind':'segments','start_m':[-.01,0],'segments':[{'kind':'line','points_m':[[.01,0]]},{'kind':'arc','points_m':[[0,.01],[-.01,0]]}]}
SPL={'kind':'spline','points_m':[[.02,0],[.01,.008],[-.01,.008],[-.02,0],[-.01,-.008],[.01,-.008]]}
EX={'base':{'kind':'extrude','profile':C,'length_m':.02}}
LO={'base':{'kind':'loft','sections':[{'station_m':0,'profile':C},{'station_m':.02,'profile':{'kind':'circle','radius_m':.008}}]}}
RE={'base':{'kind':'revolve','profile':P}}
SW={'base':{'kind':'sweep','profile':C,'path_kind':'line','path_m':[[0,0,0],[0,.05,0]]}}
class Inputs(unittest.TestCase):
 def test_normalized_idempotent(self):
  old=copy.deepcopy(LO);self.assertEqual(a.normalize(a.normalize(LO)),a.normalize(LO));self.assertEqual(old,LO)
 def test_bad_inputs(self):
  for bad in [{'kind':'circle','radius_m':False},{'kind':'polygon','points_m':[[0,0],[0,0],[1,1]]},{'kind':'segments','start_m':[0,0],'segments':[{'kind':'line','points_m':[[.1,0]]},{'kind':'line','points_m':[[.1,.1]]}]},{'kind':'circle','radius_m':.01,'code':'x'}]:
   with self.subTest(bad=bad),self.assertRaises(ValueError):a.profile(bad)
 def test_bad_feature(self):
  for f in [{'kind':'loft','sections':list(reversed(LO['base']['sections']))},{'kind':'sweep','profile':C,'path_m':[[0,0,0]]},{'kind':'revolve','profile':P,'angle_deg':0}]:
   with self.subTest(f=f),self.assertRaises(ValueError):a.feature(f)
 def test_disabled(self):
  with self.assertRaisesRegex(ValueError,'not enabled'):Server(rt.Runtime()).call('inspect_sketch',{'profile':C})
@unittest.skipUnless(importlib.util.find_spec('cadquery') and importlib.util.find_spec('OCP'),'optional CAD backend absent')
class Geometry(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.b=a.AdvancedBackend(rt.Runtime())
 def build(self,r):
  q=self.b.build(r)[3];self.assertTrue(q['solid']['valid']);self.assertEqual(q['solid']['solids'],1)
  for k in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces'):self.assertEqual(q['mesh'][k],0)
  self.assertLess(q['mesh_relative_volume_error'],.02);return q
 def test_circle(self):self.assertAlmostEqual(self.b.sketch(C)['area_m2'],math.pi*.005**2,places=12)
 def test_arc(self):self.assertAlmostEqual(self.b.sketch(ARC)['area_m2'],math.pi*.01**2/2,places=12)
 def test_spline(self):self.assertGreater(self.b.sketch(SPL)['area_m2'],0)
 def test_bowtie(self):
  with self.assertRaises(ValueError):self.b.sketch({'kind':'polygon','points_m':[[0,0],[.01,.01],[0,.01],[.01,0]]})
 def test_extrude(self):self.assertAlmostEqual(self.build(EX)['solid']['volume_m3'],math.pi*.005**2*.02,places=12)
 def test_loft(self):self.assertAlmostEqual(self.build(LO)['solid']['volume_m3'],math.pi*.02*(.005**2+.005*.008+.008**2)/3,places=12)
 def test_spline_loft(self):self.build({'base':{'kind':'loft','sections':[{'station_m':0,'profile':SPL},{'station_m':.012,'profile':{'kind':'spline','points_m':[[x*1.2,y*1.2] for x,y in SPL['points_m']]}}]}})
 def test_revolve(self):self.assertAlmostEqual(self.build(RE)['solid']['volume_m3'],math.pi*(.01**2-.005**2)*.02,places=12)
 def test_revolve_axis_cross(self):
  with self.assertRaises(ValueError):self.b.build({'base':{'kind':'revolve','profile':C}})
 def test_linear_sweep(self):self.assertAlmostEqual(self.build(SW)['solid']['volume_m3'],math.pi*.005**2*.05,places=12)
 def test_curved_sweep(self):self.build({'base':{'kind':'sweep','profile':C,'path_m':[[0,0,0],[0,.04,0],[.04,.08,0]]}})
 def test_cut_and_reconstruct(self):
  r={'base':{'kind':'extrude','profile':ARC,'axis':'z','length_m':.01},'operations':[{'operation':'subtract','feature':{'kind':'cylinder','radius_m':.003,'height_m':.02,'axis':'z','center_m':[0,.004,.005]}}]};q=self.build(r);self.assertAlmostEqual(q['solid']['volume_m3'],math.pi*(.01**2/2-.003**2)*.01,places=12);self.assertEqual(q['geometry_sha256'],self.build(q['recipe'])['geometry_sha256'])
 def test_export(self):
  with tempfile.TemporaryDirectory() as d:
   b=a.AdvancedBackend(rt.Runtime(d));q=b.export(RE,['step','obj','stl']);self.assertTrue(q['validation']['step']['valid_solid']);self.assertTrue(q['validation']['obj']['indices_exact'])
   for n,e in q['files'].items():self.assertEqual(rt.sha((Path(q['output_directory'])/n).read_bytes()),e['sha256'])
 def test_protocol(self):
  with tempfile.TemporaryDirectory() as d:
   msgs=[{'id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18'}},{'method':'notifications/initialized'},{'id':2,'method':'tools/list'},{'id':3,'method':'tools/call','params':{'name':'inspect_sketch','arguments':{'profile':ARC}}},{'id':4,'method':'tools/call','params':{'name':'export_feature_model','arguments':{'recipe':EX,'formats':['step']}}}]
   p=subprocess.run([sys.executable,str(Path(__file__).with_name('cad_mcp.py')),'--workspace',d,'--enable-solid','--enable-memory','--enable-advanced'],input=''.join(json.dumps({'jsonrpc':'2.0',**m})+'\n' for m in msgs),text=True,capture_output=True,timeout=90);self.assertEqual(p.returncode,0,p.stderr);r=[json.loads(x)['result'] for x in p.stdout.splitlines()];self.assertEqual(len(r[1]['tools']),27);self.assertFalse(r[2]['isError']);self.assertFalse(r[3]['isError'])
if __name__=='__main__':unittest.main()
