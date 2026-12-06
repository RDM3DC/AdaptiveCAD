"""Bounded general-purpose B-rep offset, hollow and inspection tools.
Metres externally, millimetres inside OCCT. No filesystem arguments.
"""
import math
import re
import tempfile
from pathlib import Path
import numpy as np
import cad_runtime as rt
import solid_backend as sb


def normalize_operation(op):
    k=op['operation']
    common=('operation','distance_m','join')
    if k=='offset':
        rt.obj_keys(op,common,('operation','distance_m'))
    elif k=='hollow':
        rt.obj_keys(op,common+('stage_sha256','face_ids'),('operation','distance_m','stage_sha256','face_ids'))
    else: raise ValueError('unknown surface operation')
    d=rt.number(op['distance_m'],-.05,.05)
    if abs(d)<.00005: raise ValueError('offset magnitude must be at least 0.05 mm')
    join=op.get('join','intersection')
    if join not in ('arc','intersection'): raise ValueError('join must be arc or intersection')
    r=dict(operation=k,distance_m=d,join=join)
    if k=='hollow':
        ids=op['face_ids']; stage=op['stage_sha256']
        if not isinstance(ids,list) or len(ids)>16 or any(not isinstance(x,str) or re.fullmatch('[0-9a-f]{64}',x) is None for x in [stage,*ids]) or len(set(ids))!=len(ids): raise ValueError('invalid or duplicate face selection digest')
        r.update(stage_sha256=stage,face_ids=sorted(ids))
    return r


def face_inventory(s,prefix,versions):
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    faces=s.Faces()
    if len(faces)>128: raise ValueError('face inventory exceeds 128-face budget')
    def rounded(v):
        return [round(float(x),9) or 0.0 for x in v]
    entries=[]; lookup={}
    for f in faces:
        box=Bnd_Box();BRepBndLib.AddOptimal_s(f.wrapped,box,False,False)
        d=dict(surface_type=f.geomType(),area_m2=round(f.Area()/1e6,12),center_m=rounded(np.asarray(f.Center().toTuple())/1000),bounds_m=rounded(np.asarray(box.Get())/1000),edge_lengths_m=sorted(rounded([e.Length()/1000 for e in f.Edges()])))
        if f.geomType()=='PLANE': d['normal']=rounded(f.normalAt().toTuple())
        key=rt.sha(rt.encode(d));lookup.setdefault(key,[]).append(f);entries.append(dict(face_id=key,**d))
    entries.sort(key=lambda d:d['face_id'])
    stage=rt.sha(rt.encode(dict(prefix=prefix,versions=versions,faces=entries)))
    for d in entries:d['selectable']=len(lookup[d['face_id']])==1
    return dict(stage_sha256=stage,faces=entries,units='m',scope='Stage-scoped descriptors, not persistent topological naming; ambiguous descriptors cannot be selected.'),lookup


def apply(cq,s,op,prefix,versions):
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape
    from OCP.GeomAbs import GeomAbs_Arc,GeomAbs_Intersection
    from OCP.Standard import Standard_Failure
    d=op['distance_m']*1000; before=s.Volume()
    try:
        if op['operation']=='hollow':
            inv,lookup=face_inventory(s,prefix,versions)
            if inv['stage_sha256']!=op['stage_sha256']: raise ValueError('stale face selection; inspect preceding stage again')
            if any(len(lookup.get(i,[]))!=1 for i in op['face_ids']): raise ValueError('unknown or ambiguous face selection')
            if len(op['face_ids'])==len(s.Faces()): raise ValueError('cannot remove every face')
            candidate=s.hollow([lookup[i][0] for i in op['face_ids']],d,kind=op['join'])
        else:
            b=BRepOffsetAPI_MakeOffsetShape(); b.PerformByJoin(s.wrapped,d,.0001,Join=GeomAbs_Intersection if op['join']=='intersection' else GeomAbs_Arc)
            if not b.IsDone(): raise ValueError('offset builder failed')
            candidate=cq.Shape.cast(b.Shape())
        result=sb.solid_gate(candidate.clean())
        after=result.Volume(); tol=max(1e-6,before*1e-9)
        if op['operation']=='offset' and ((d>0 and after<=before+tol) or (d<0 and after>=before-tol)):raise ValueError('offset volume direction failed')
        if op['operation']=='hollow' and d<0 and after>=before-tol:raise ValueError('inward hollow did not remove material')
        if op['operation']=='hollow' and not op['face_ids'] and len(result.Shells())!=2:raise ValueError('sealed hollow requires outer and inner shells')
        return result,dict(operation=op['operation'],distance_m=op['distance_m'],join=op['join'],selected_face_ids=op.get('face_ids',[]),shell_count=len(result.Shells()),volume_delta_m3=(after-before)/1e9,**sb.summary(result))
    except (Standard_Failure,RuntimeError,IndexError) as exc:
        raise ValueError('offset/hollow kernel failed; revise distance or geometry: '+str(exc)) from exc


def section(cq,s,axis,station_m):
    if axis not in ('x','y','z'):raise ValueError('section axis must be x, y or z')
    station=rt.number(station_m,-10,10);i='xyz'.index(axis)
    bounds=sb.summary(s)['bounds_m'];n=np.eye(3)[i];p=n*station*1000
    if not bounds[0][i]+1e-9<station<bounds[1][i]-1e-9:raise ValueError('section station must be strictly inside solid bounds')
    shape=s.intersect(cq.Face.makePlane(basePnt=tuple(p),dir=tuple(n)))
    faces=shape.Faces()
    if not faces or not shape.isValid():raise ValueError('empty or invalid section')
    return dict(axis=axis,station_m=station,regions=len(faces),area_m2=sum(f.Area() for f in faces)/1e6,perimeter_m=sum(e.Length() for f in faces for e in f.Edges())/1000,scope='Planar material cross-section; perimeter sums region boundaries. Not a global wall thickness measurement.')


def material_intervals(s,origin_m,direction):
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.gp import gp_Lin,gp_Pnt,gp_Dir
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN,TopAbs_ON
    origin=np.array(sb.triple(origin_m,-10,10))*1000
    vec=np.array(sb.triple(direction,-1,1));norm=np.linalg.norm(vec)
    if norm<1e-9:raise ValueError('direction must be nonzero')
    vec/=norm
    bounds=np.asarray(sb.summary(s)['bounds_m'])*1000
    radius=float(np.max(np.linalg.norm(np.array([[x,y,z] for x in bounds[:,0] for y in bounds[:,1] for z in bounds[:,2]])-origin,axis=1)))+1.
    obj=IntCurvesFace_ShapeIntersector();obj.Load(s.wrapped,1e-7);obj.Perform(gp_Lin(gp_Pnt(*origin),gp_Dir(*vec)),-radius,radius)
    if not obj.IsDone():raise ValueError('line intersection failed')
    raw=sorted(obj.WParameter(i) for i in range(1,obj.NbPnt()+1))
    hits=[]
    for t in raw:
        if not hits or t-hits[-1]>1e-6:hits.append(t)
    intervals=[];classifier=BRepClass3d_SolidClassifier(s.wrapped)
    for a,b in zip(hits,hits[1:]):
        classifier.Perform(gp_Pnt(*(origin+vec*(a+b)/2)),1e-7)
        if classifier.State()==TopAbs_ON:raise ValueError('line overlaps boundary; choose an interior transverse sample')
        if classifier.State()==TopAbs_IN:
            intervals.append(dict(start_m=a/1000,end_m=b/1000,length_m=(b-a)/1000))
    return dict(origin_m=(origin/1000).tolist(),direction=vec.tolist(),intersections=len(hits),intervals=intervals,total_material_length_m=sum(x['length_m'] for x in intervals),scope='Material intervals along one infinite line. Not a normal-thickness or minimum-wall certificate; tangencies/coincident surfaces may be ambiguous.')


def step_diagnostic(cq,s):
    from OCP.IFSelect import IFSelect_RetDone
    a=sb.summary(s)
    try:
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'probe.step'
            if s.exportStep(str(p),unit='MM',outputUnit='MM')!=IFSelect_RetDone:raise ValueError('STEP writer failed')
            data=p.read_bytes(); restored=sb.solid_gate(cq.importers.importStep(str(p),unit='MM').val())
            b=sb.summary(restored)
    except Exception as e:
        return dict(status='blocked',reason=str(e),source=a,volume_relative_limit=1e-7,bound_limit_m=1e-6)
    err=abs(a['volume_m3']-b['volume_m3'])/a['volume_m3'];bd=float(np.max(np.abs(np.asarray(a['bounds_m'])-np.asarray(b['bounds_m']))))
    return dict(status='passed' if err<=1e-7 and bd<=1e-6 else 'blocked',source=a,restored=b,volume_relative_error=err,max_bound_error_m=bd,volume_relative_limit=1e-7,bound_limit_m=1e-6,step_bytes=len(data),step_sha256=rt.sha(data),scope='Temporary STEP numeric readback; no model published; no exact B-rep identity or arbitrary imported STEP validation.')
