import copy,importlib.util,math,tempfile,unittest,json,subprocess,sys
from pathlib import Path
from unittest.mock import patch
import advanced_modeling as a
import surface_tools as st
import cad_runtime as rt

@unittest.skipUnless(importlib.util.find_spec('cadquery') and importlib.util.find_spec('OCP'),'optional backend absent')
class SurfaceTools(unittest.TestCase):
    def setUp(self):
        self.b=a.AdvancedBackend(rt.Runtime());self.r={'base':{'kind':'box','size_m':[.06,.03,.04]}}
    def inventory(self,r=None):return self.b.call('inspect_feature_faces',{'recipe':self.r if r is None else r})
    def hollow(self,r=None,d=-.002,open_face=True):
        r=copy.deepcopy(self.r if r is None else r);i=self.inventory(r)
        ids=[next(f['face_id'] for f in i['faces'] if f.get('normal')==[0,1,0])] if open_face else []
        r.setdefault('operations',[]).append(dict(operation='hollow',distance_m=d,stage_sha256=i['stage_sha256'],face_ids=ids));return r
    def report(self,r):
        q=self.b.build(r)[3];self.assertTrue(q['solid']['valid']);self.assertLess(q['mesh_relative_volume_error'],.02)
        for key in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces'):self.assertEqual(q['mesh'][key],0)
        return q
    def test_face_inventory(self):
        i=self.inventory();self.assertEqual(i,self.inventory());self.assertEqual(len(i['faces']),6);self.assertTrue(all(f['selectable'] for f in i['faces']));self.assertAlmostEqual(sum(f['area_m2'] for f in i['faces']),.0108,places=12)
    def test_inward_offset(self):
        r={**self.r,'operations':[{'operation':'offset','distance_m':-.002}]};self.assertAlmostEqual(self.report(r)['solid']['volume_m3'],.056*.026*.036,places=13)
    def test_outward_offset(self):
        r={**self.r,'operations':[{'operation':'offset','distance_m':.002}]};self.assertAlmostEqual(self.report(r)['solid']['volume_m3'],.064*.034*.044,places=13)
    def test_open_box(self):
        r=self.hollow();old=copy.deepcopy(r);q=self.report(r);self.assertAlmostEqual(q['solid']['volume_m3'],.06*.03*.04-.056*.028*.036,places=13);self.assertEqual(q['history'][-1]['shell_count'],1);self.assertEqual(old,r)
    def test_sealed_box(self):
        r=self.hollow(open_face=False);q=self.report(r);self.assertAlmostEqual(q['solid']['volume_m3'],.06*.03*.04-.056*.026*.036,places=13);self.assertEqual(q['history'][-1]['shell_count'],2)
    def test_open_cylinder(self):
        r=self.hollow({'base':{'kind':'cylinder','radius_m':.015,'height_m':.04}});q=self.report(r);self.assertAlmostEqual(q['solid']['volume_m3'],math.pi*(.015**2*.04-.013**2*.038),places=13)
    def test_conical_loft_normal_offset(self):
        c=lambda r:dict(kind='circle',radius_m=r)
        r=self.hollow({'base':{'kind':'loft','axis':'y','sections':[{'station_m':0,'profile':c(.01)},{'station_m':.03,'profile':c(.018)}],'ruled':True}},d=-.0015)
        self.report(r)
        q=self.b.call('measure_material_line',{'recipe':r,'origin_m':[0,.015,0],'direction':[1,0,0]})
        expected=.0015*math.sqrt(1+(.008/.03)**2)
        self.assertEqual(len(q['intervals']),2)
        for i in q['intervals']:self.assertAlmostEqual(i['length_m'],expected,places=12)
    def test_outward_hollow(self):
        r=self.hollow(d=.002,open_face=False);q=self.report(r);self.assertAlmostEqual(q['solid']['volume_m3'],.064*.034*.044-.06*.03*.04,places=13)
    def test_stale_face(self):
        r=self.hollow();r['base']['size_m'][0]=.07
        with self.assertRaisesRegex(ValueError,'stale face selection'):self.b.build(r)
    def test_unknown_face(self):
        r=self.hollow();r['operations'][-1]['face_ids']=['a'*64]
        with self.assertRaisesRegex(ValueError,'unknown or ambiguous'):self.b.build(r)
    def test_remove_all(self):
        r=self.hollow();r['operations'][-1]['face_ids']=[f['face_id'] for f in self.inventory()['faces']]
        with self.assertRaisesRegex(ValueError,'every face'):self.b.build(r)
    def test_bad_input(self):
        for op in ({'operation':'offset','distance_m':0},{'operation':'offset','distance_m':False},{'operation':'offset','distance_m':.001,'join':'bad'},{'operation':'offset','distance_m':.001,'path':'x'}):
            with self.subTest(op=op),self.assertRaises(ValueError):a.normalize({**self.r,'operations':[op]})
    def test_section(self):
        q=self.b.call('inspect_section',{'recipe':self.hollow(),'axis':'y','station_m':0});self.assertEqual(q['regions'],1);self.assertAlmostEqual(q['area_m2'],.06*.04-.056*.036,places=13);self.assertAlmostEqual(q['perimeter_m'],.384,places=12)
    def test_section_outside(self):
        with self.assertRaises(ValueError):self.b.call('inspect_section',{'recipe':self.r,'axis':'y','station_m':1})
    def test_material_intervals(self):
        q=self.b.call('measure_material_line',{'recipe':self.hollow(),'origin_m':[0,0,0],'direction':[1,0,0]});self.assertEqual(len(q['intervals']),2);self.assertEqual(q['intersections'],4)
        for i in q['intervals']:self.assertAlmostEqual(i['length_m'],.002,places=13)
    def test_line_invalid(self):
        with self.assertRaises(ValueError):self.b.call('measure_material_line',{'recipe':self.r,'origin_m':[0,0,0],'direction':[0,0,0]})
    def test_step_diagnostic(self):
        q=self.b.call('diagnose_step',{'recipe':self.hollow()});self.assertEqual(q['status'],'passed');self.assertLess(q['volume_relative_error'],1e-7);self.assertLessEqual(q['max_bound_error_m'],1e-6)
    def test_step_mismatch_control(self):
        s=self.b.build(self.r)[1];real=st.sb.summary(s);bad=copy.deepcopy(real);bad['volume_m3']*=1.01
        with patch.object(st.sb,'summary',side_effect=[real,bad]):q=st.step_diagnostic(self.b.cq,s)
        self.assertEqual(q['status'],'blocked');self.assertEqual(q['volume_relative_limit'],1e-7)
    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            q=a.AdvancedBackend(rt.Runtime(d)).export(self.hollow(),['step','obj','stl']);self.assertTrue(q['validation']['step']['valid_solid']);self.assertTrue(q['validation']['obj']['indices_exact'])
            for n,e in q['files'].items():self.assertEqual(rt.sha((Path(q['output_directory'])/n).read_bytes()),e['sha256'])
    def test_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            reqs=[{'id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18'}},{'method':'notifications/initialized'},{'id':2,'method':'tools/list'},{'id':3,'method':'tools/call','params':{'name':'inspect_feature_faces','arguments':{'recipe':self.r}}},{'id':4,'method':'tools/call','params':{'name':'measure_material_line','arguments':{'recipe':self.r,'origin_m':[0,0,0],'direction':[1,0,0]}}}]
            p=subprocess.run([sys.executable,'cad_mcp.py','--workspace',d,'--enable-solid','--enable-memory','--enable-advanced'],input=''.join(json.dumps({'jsonrpc':'2.0',**r})+'\n' for r in reqs),text=True,capture_output=True,timeout=90);self.assertEqual(p.returncode,0,p.stderr);r=[json.loads(x)['result'] for x in p.stdout.splitlines()];self.assertEqual(len(r[1]['tools']),27);self.assertFalse(r[2]['isError']);self.assertFalse(r[3]['isError'])
