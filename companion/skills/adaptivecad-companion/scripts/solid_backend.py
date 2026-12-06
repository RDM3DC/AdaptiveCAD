"""Optional bounded CadQuery/OCCT solid backend. Separate from pinned mesh kernel.
All recipe coordinates are metres, Y up. OCCT operates in millimetres.
Only explicit primitives and a bounded sequential CSG program are accepted.
"""
import argparse
import importlib.metadata as metadata
import json
import math
from pathlib import Path
import sys
import tempfile

import numpy as np
import cad_runtime as rt


def load_backend():
    try:
        import cadquery as cq
        from OCP.Standard import Standard_Failure
    except ImportError as exc:
        raise ValueError('solid backend requires an isolated CadQuery/OCP environment') from exc
    return cq, Standard_Failure


def triple(value, lo, hi):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError('expected three coordinates')
    return [rt.number(x, lo, hi) for x in value]


def normalize_primitive(p):
    if not isinstance(p, dict):
        raise ValueError('expected primitive object')
    k = p.get('kind')
    center = triple(p.get('center_m', [0,0,0]), -5, 5)
    if k == 'box':
        rt.obj_keys(p, ('kind','size_m','center_m','edge_finish'), ('kind','size_m'))
        size = triple(p['size_m'], .005, 2)
        r = dict(kind=k, size_m=size, center_m=center)
        if 'edge_finish' in p:
            f = p['edge_finish']
            rt.obj_keys(f, ('kind','size_m'), ('kind','size_m'))
            if f['kind'] not in ('fillet','chamfer'):
                raise ValueError('edge finish must be fillet or chamfer')
            r['edge_finish'] = dict(kind=f['kind'], size_m=rt.number(f['size_m'], .001, min(size)/3))
        return r
    if k == 'cylinder':
        rt.obj_keys(p, ('kind','radius_m','height_m','center_m','axis'), ('kind','radius_m','height_m'))
        axis = p.get('axis','y')
        if axis not in ('x','y','z'): raise ValueError('axis must be x, y or z')
        return dict(kind=k,radius_m=rt.number(p['radius_m'],.0025,1),height_m=rt.number(p['height_m'],.005,2),center_m=center,axis=axis)
    raise ValueError('supported primitives: box, cylinder')


def normalize(recipe):
    rt.obj_keys(recipe, ('base','operations','mesh_tolerance_m','anchors'), ('base',))
    ops=recipe.get('operations',[])
    if not isinstance(ops,list) or len(ops)>8: raise ValueError('at most eight Boolean operations')
    result=dict(base=normalize_primitive(recipe['base']),operations=[],mesh_tolerance_m=rt.number(recipe.get('mesh_tolerance_m',.0002),.00005,.001),anchors=[])
    for op in ops:
        rt.obj_keys(op,('operation','primitive'),('operation','primitive'))
        if op['operation'] not in ('union','subtract','intersect'): raise ValueError('invalid Boolean operation')
        result['operations'].append(dict(operation=op['operation'],primitive=normalize_primitive(op['primitive'])))
    anchors=recipe.get('anchors',[])
    if not isinstance(anchors,list) or len(anchors)>32: raise ValueError('at most 32 anchors')
    seen=set()
    for a in anchors:
        rt.obj_keys(a,('id','position_m'),('id','position_m'))
        name=rt.assembly_name(a['id'])
        if name in seen: raise ValueError('duplicate anchor')
        seen.add(name)
        result['anchors'].append(dict(id=name,position_m=triple(a['position_m'],-5,5)))
    return result


def solid_gate(shape):
    solids=shape.Solids()
    # Reject empty, disconnected or non-solid output rather than guessing intent.
    if len(solids)!=1 or not shape.isValid() or not solids[0].isValid():
        raise ValueError('expected one valid solid; empty, disconnected or invalid result')
    solid=solids[0]
    # Reject compound results containing additional non-solid faces/wires.
    if len(shape.Faces())!=len(solid.Faces()) or len(shape.Edges())!=len(solid.Edges()) or len(shape.Vertices())!=len(solid.Vertices()):
        raise ValueError('unexpected extra topology outside the solid')
    if not math.isfinite(solid.Volume()) or solid.Volume()<=1e-6:
        raise ValueError('nonpositive or too-small solid volume')
    return solid


def make(cq,p):
    center=np.asarray(p['center_m'])*1000
    if p['kind']=='box':
        size=np.asarray(p['size_m'])*1000
        s=cq.Solid.makeBox(*size.tolist(),cq.Vector(*(center-size/2).tolist()))
        if 'edge_finish' in p:
            f=p['edge_finish']; amount=f['size_m']*1000
            s=s.fillet(amount,s.Edges()) if f['kind']=='fillet' else s.chamfer(amount,None,s.Edges())
    else:
        axis=np.eye(3)['xyz'.index(p['axis'])]; height=p['height_m']*1000
        s=cq.Solid.makeCylinder(p['radius_m']*1000,height,cq.Vector(*(center-axis*height/2).tolist()),cq.Vector(*axis.tolist()))
    return solid_gate(s)


def summary(s):
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    b=Bnd_Box()
    # Do not let cached tessellation deflection enlarge the analytic bounds.
    BRepBndLib.AddOptimal_s(s.wrapped,b,False,False)
    bounds=np.asarray(b.Get()).reshape(2,3)/1000
    return dict(valid=True,solids=1,faces=len(s.Faces()),edges=len(s.Edges()),vertices=len(s.Vertices()),volume_m3=s.Volume()/1e9,surface_area_m2=s.Area()/1e6,bounds_m=bounds.tolist())


def tessellate(s,tolerance):
    vertices, faces=s.tessellate(tolerance*1000,0.12)
    v=np.array([x.toTuple() for x in vertices],dtype=np.float64)/1000
    f=np.asarray(faces,dtype=np.int32)
    if len(v)>200000 or len(f)>100000: raise ValueError('solid tessellation budget exceeded; increase mesh tolerance or simplify')
    # Shared CAD face boundaries can repeat vertices. Weld within a fixed
    # coordinate grid of 1 nm in metres. Keep first coordinate, never snap it.
    _, first, inv=np.unique(np.rint(v/1e-9).astype(np.int64),axis=0,return_index=True,return_inverse=True)
    if len(first)>rt.MAX_VERTICES: raise ValueError('solid indexed vertex budget exceeded')
    faces=inv[f]
    # OCCT fillet poles can have repeated-index zero-area triangles after welding.
    # Remove only these collapsed triangles, report the count, and recheck closure.
    keep=(faces[:,0]!=faces[:,1])&(faces[:,1]!=faces[:,2])&(faces[:,0]!=faces[:,2])
    collapsed=int(np.count_nonzero(~keep))
    m=rt.kernel.Mesh(v[first],faces[keep].astype(np.int32))
    stats=rt.kernel.mesh_report(m)
    if any(stats[k] for k in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces')) or stats['signed_volume']<=0:
        raise ValueError('solid mesh failed indexed closure/orientation gate')
    vol=s.Volume()/1e9; err=abs(stats['signed_volume']-vol)/vol
    if not math.isfinite(err) or err>.02: raise ValueError('mesh volume differs from B-rep by more than 2%; reduce tolerance or simplify')
    return m, stats,err,collapsed


class SolidBackend:
    def __init__(self,runtime):
        self.cq,self.failure=load_backend(); self.runtime=runtime
        self.versions={n:metadata.version(n) for n in ('cadquery','cadquery-ocp','numpy')}
    def capabilities(self):
        return dict(backend='CadQuery/OCP',versions=self.versions,units='m',axes='Y up',exports_enabled=self.runtime.workspace is not None,operations=['solid_capabilities','inspect_solid','export_solid'],scope='Optional external B-rep backend; not native CADadaptive2.5 or the bundled organic mesh kernel.')
    def build(self,recipe):
        r=normalize(recipe)
        try:
            s=make(self.cq,r['base']); history=[{'operation':'base',**summary(s)}]
            for op in r['operations']:
                other=make(self.cq,op['primitive']); before=s.Volume()
                func={'union':s.fuse,'subtract':s.cut,'intersect':s.intersect}[op['operation']]
                result=solid_gate(func(other).clean()); after=result.Volume()
                tol=max(1e-6,abs(before)*1e-9)
                if (op['operation']=='union' and after<before-tol) or (op['operation']!='union' and after>before+tol): raise ValueError('Boolean volume monotonicity failed')
                s=result; history.append({'operation':op['operation'],'volume_delta_m3':(after-before)/1e9,**summary(s)})
            report=dict(backend='CadQuery/OCP',versions=self.versions,algorithm='bounded-solid-csg/v1',recipe=r,recipe_sha256=rt.sha(rt.encode(r)),units='m',axes='Y up',solid=summary(s),history=history,anchors=r['anchors'],scope='B-rep validity and numeric volume, plus indexed mesh checks. Anchors are metadata, not constraints or surface attachments. No general self-intersection, structural or fabrication certification.')
            m,stats,err,collapsed=tessellate(s,r['mesh_tolerance_m']);report.update(mesh=stats,mesh_relative_volume_error=err,collapsed_tessellation_triangles_removed=collapsed,geometry_sha256=rt.sha(rt.canonical(m)))
            return r,s,m,report
        except self.failure as exc:
            raise ValueError('OCCT rejected geometry operation: '+str(exc)) from exc
    def export(self,recipe,formats):
        if not isinstance(formats,list) or not formats or len(formats)>3 or any(not isinstance(x,str) or x not in ('obj','stl','step') for x in formats) or len(set(formats))!=len(formats): raise ValueError('formats must be distinct obj, stl, step')
        if self.runtime.workspace is None: raise ValueError('exports disabled; configure trusted workspace')
        if self.runtime.jobs>=rt.MAX_JOBS: raise ValueError('session export limit reached')
        r,s,m,report=self.build(recipe)
        files={'recipe.json':rt.encode(r)+b'\n'}; validation={}
        for fmt in formats:
            if fmt=='step': continue
            data=rt.obj_bytes(m) if fmt=='obj' else rt.stl_bytes(m)
            validation[fmt]=rt.verify_obj(data,m) if fmt=='obj' else rt.verify_stl(data,m)
            files['model.'+fmt]=data
        # Validate STEP in a private temp directory before publishing a job.
        if 'step' in formats:
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/'model.step'
                try:
                    status=s.exportStep(str(p),unit='MM',outputUnit='MM')
                    from OCP.IFSelect import IFSelect_RetDone
                    if status != IFSelect_RetDone: raise ValueError('STEP writer failed')
                    restored=solid_gate(self.cq.importers.importStep(str(p),unit='MM').val())
                except self.failure as exc: raise ValueError('STEP roundtrip failed: '+str(exc)) from exc
                a,b=summary(s),summary(restored)
                err=abs(a['volume_m3']-b['volume_m3'])/a['volume_m3']
                bounds=float(np.max(np.abs(np.asarray(a['bounds_m'])-np.asarray(b['bounds_m']))))
                if err>1e-7 or bounds>1e-6: raise ValueError('STEP roundtrip volume/bounds mismatch')
                validation['step']={'valid_solid':True,'volume_relative_error':err,'max_bound_error_m':bounds,'file_units':'mm','scope':'numeric volume/bounds and validity, not exact topology or B-rep equality'}
                files['model.step']=p.read_bytes()
        report.update(file_units={'obj':'m','stl':'mm (unitless format)','step':'mm'},files={n:{'bytes':len(v),'sha256':rt.sha(v)} for n,v in files.items()},validation=validation)
        job=Path(tempfile.mkdtemp(prefix='adaptivecad-solid-',dir=self.runtime.workspace));self.runtime.jobs+=1
        for n,b in files.items():
            with (job/n).open('xb') as f: f.write(b)
            if rt.sha((job/n).read_bytes())!=report['files'][n]['sha256']: raise RuntimeError('disk readback failed')
        with (job/'report.json').open('xb') as f: f.write(rt.encode(report)+b'\n')
        return {**report,'output_directory':str(job),'report_sha256':rt.sha((job/'report.json').read_bytes())}
    def call(self,name,args):
        if name=='solid_capabilities': rt.obj_keys(args,());return self.capabilities()
        if name=='inspect_solid': rt.obj_keys(args,('recipe',),('recipe',));return self.build(args['recipe'])[3]
        if name=='export_solid': rt.obj_keys(args,('recipe','formats'),('recipe','formats'));return self.export(args['recipe'],args['formats'])
        raise ValueError('unknown solid tool')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('operation',choices=['solid_capabilities','inspect_solid','export_solid']);p.add_argument('--workspace');a=p.parse_args()
    try:
        raw=sys.stdin.buffer.read(rt.MAX_REQUEST+1); result=SolidBackend(rt.Runtime(a.workspace)).call(a.operation,rt.decode(raw) if raw.strip() else {})
        print(json.dumps(result,indent=2,allow_nan=False));return 0
    except (ValueError,OSError,RuntimeError,OverflowError,TypeError,RecursionError) as e:
        print(json.dumps({'status':'blocked','reason':str(e)}));return 1

if __name__=='__main__':sys.exit(main())
