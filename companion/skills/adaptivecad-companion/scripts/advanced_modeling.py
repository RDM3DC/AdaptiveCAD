"""Bounded general-purpose sketch/feature modeling using CadQuery/OCP.
Recipe lengths are metres, internal OCCT millimetres, Y up. No arbitrary code.
"""
import argparse
import json
import math
import re
import sys
import numpy as np
import cad_runtime as rt
import solid_backend as sb
import surface_tools as st


def seq(v, lo, hi, label):
    if not isinstance(v, list) or not lo <= len(v) <= hi:
        raise ValueError(f'{label}: expected {lo}..{hi} entries')
    return v


def point(v, dim=2):
    return [rt.number(x,-5,5) for x in seq(v,dim,dim,'point')]


def distinct(points):
    if len({tuple(p) for p in points}) != len(points):
        raise ValueError('repeated sketch/path points')
    return points


def profile(p):
    if not isinstance(p,dict): raise ValueError('expected profile object')
    k=p.get('kind')
    if k=='circle':
        rt.obj_keys(p,('kind','radius_m','center_m'),('kind','radius_m'))
        return dict(kind=k,radius_m=rt.number(p['radius_m'],.0001,1),center_m=point(p.get('center_m',[0,0])))
    if k in ('polygon','spline'):
        rt.obj_keys(p,('kind','points_m'),('kind','points_m'))
        return dict(kind=k,points_m=distinct([point(q) for q in seq(p['points_m'],3 if k=='polygon' else 4,64,'profile points')]))
    if k=='segments':
        rt.obj_keys(p,('kind','start_m','segments'),('kind','start_m','segments'))
        start=point(p['start_m']); last=start; out=[]
        for e in seq(p['segments'],2,64,'segments'):
            rt.obj_keys(e,('kind','points_m'),('kind','points_m'))
            kind=e['kind']; limits={'line':(1,1),'arc':(2,2),'spline':(2,32)}
            if not isinstance(kind,str) or kind not in limits: raise ValueError('unsupported sketch segment')
            q=[point(v) for v in seq(e['points_m'],*limits[kind],'segment points')]
            distinct([last]+q); out.append(dict(kind=kind,points_m=q));last=q[-1]
        if last!=start: raise ValueError('sketch segments must explicitly close at start')
        return dict(kind=k,start_m=start,segments=out)
    raise ValueError('profile kind must be circle, polygon, spline or segments')


def axis(v):
    if v not in ('x','y','z'): raise ValueError('axis must be x, y, z')
    return v


def feature(f):
    if not isinstance(f,dict): raise ValueError('expected feature object')
    k=f.get('kind')
    if k in ('box','cylinder'): return sb.normalize_primitive(f)
    if k=='loft':
        rt.obj_keys(f,('kind','axis','sections','ruled'),('kind','sections'))
        rows=[]
        for s in seq(f['sections'],2,16,'loft sections'):
            rt.obj_keys(s,('station_m','profile'),('station_m','profile'))
            rows.append(dict(station_m=rt.number(s['station_m'],-5,5),profile=profile(s['profile'])))
        if any(b['station_m']-a['station_m']<1e-5 for a,b in zip(rows,rows[1:])): raise ValueError('loft stations must increase by at least 10 micrometres')
        ruled=f.get('ruled',False)
        if type(ruled)!=bool: raise ValueError('ruled must be boolean')
        return dict(kind=k,axis=axis(f.get('axis','y')),sections=rows,ruled=ruled)
    if k=='extrude':
        rt.obj_keys(f,('kind','profile','axis','origin_m','length_m'),('kind','profile','length_m'))
        return dict(kind=k,profile=profile(f['profile']),axis=axis(f.get('axis','y')),origin_m=point(f.get('origin_m',[0,0,0]),3),length_m=rt.number(f['length_m'],.0001,2))
    if k=='revolve':
        rt.obj_keys(f,('kind','profile','angle_deg','origin_m'),('kind','profile'))
        p=profile(f['profile'])
        # Radial/axial XY sketch, entire wire must lie on nonnegative X.
        return dict(kind=k,profile=p,angle_deg=rt.number(f.get('angle_deg',360),1,360),origin_m=point(f.get('origin_m',[0,0,0]),3))
    if k=='sweep':
        rt.obj_keys(f,('kind','profile','path_m','path_kind'),('kind','profile','path_m'))
        path_kind=f.get('path_kind','spline')
        if path_kind not in ('line','spline'): raise ValueError('path_kind must be line or spline')
        p=distinct([point(q,3) for q in seq(f['path_m'],2 if path_kind=='line' else 3,2 if path_kind=='line' else 32,'sweep path')])
        return dict(kind=k,profile=profile(f['profile']),path_m=p,path_kind=path_kind)
    raise ValueError('unknown modeling feature')


def normalize(r):
    rt.obj_keys(r,('base','operations','mesh_tolerance_m'),('base',))
    ops=[]
    for o in seq(r.get('operations',[]),0,8,'Boolean operations'):
        if not isinstance(o,dict): raise ValueError('expected operation object')
        if o.get('operation') in ('offset','hollow'):
            ops.append(st.normalize_operation(o))
        elif o.get('operation') in ('fillet','chamfer'):
            rt.obj_keys(o,('operation','size_m','stage_sha256','edge_ids'),('operation','size_m','stage_sha256','edge_ids'))
            ids=seq(o['edge_ids'],1,16,'selected edges')
            if any(not isinstance(i,str) or not re.fullmatch('[0-9a-f]{64}',i) for i in [o['stage_sha256'],*ids]) or len(set(ids))!=len(ids): raise ValueError('invalid or duplicate edge selection digest')
            ops.append(dict(operation=o['operation'],size_m=rt.number(o['size_m'],.00005,.2),stage_sha256=o['stage_sha256'],edge_ids=sorted(ids)))
        else:
            rt.obj_keys(o,('operation','feature'),('operation','feature'))
            if o['operation'] not in ('union','subtract','intersect'): raise ValueError('unsupported feature operation')
            ops.append(dict(operation=o['operation'],feature=feature(o['feature'])))
    return dict(base=feature(r['base']),operations=ops,mesh_tolerance_m=rt.number(r.get('mesh_tolerance_m',.0001),.00005,.001))


def plane(cq,a,origin):
    i='xyz'.index(a); n=np.eye(3)[i]; u=np.eye(3)[1 if i==0 else 0]
    return cq.Plane(cq.Vector(*(np.array(origin)*1000)),xDir=tuple(u),normal=tuple(n))


def wire(cq,p,pl):
    def v(q): return pl.toWorldCoords(cq.Vector(q[0]*1000,q[1]*1000,0))
    k=p['kind']
    if k=='circle':
        w=cq.Wire.makeCircle(p['radius_m']*1000,v(p['center_m']),pl.zDir)
    elif k=='polygon':
        pts=[v(q) for q in p['points_m']];w=cq.Wire.makePolygon(pts,close=True)
    elif k=='spline':
        w=cq.Wire.assembleEdges([cq.Edge.makeSpline([v(q) for q in p['points_m']],periodic=True)])
    else:
        edges=[]; last=v(p['start_m'])
        for s in p['segments']:
            q=[last]+[v(x) for x in s['points_m']]
            edges.append({'line':lambda:cq.Edge.makeLine(*q),'arc':lambda:cq.Edge.makeThreePointArc(*q),'spline':lambda:cq.Edge.makeSpline(q)}[s['kind']]());last=q[-1]
        w=cq.Wire.assembleEdges(edges)
    face=cq.Face.makeFromWires(w)
    if not w.IsClosed() or not w.isValid() or not face.isValid() or face.Area()<=1e-6: raise ValueError('invalid or zero area closed sketch')
    return w,face


def make(cq,f):
    k=f['kind']
    if k in ('box','cylinder'): return sb.make(cq,f)
    if k=='loft':
        rings=[]
        for s in f['sections']:
            pos=[0.,0.,0.];pos['xyz'.index(f['axis'])]=s['station_m'];rings.append(wire(cq,s['profile'],plane(cq,f['axis'],pos))[0])
        shape=cq.Solid.makeLoft(rings,ruled=f['ruled'])
    elif k=='extrude':
        pl=plane(cq,f['axis'],f['origin_m']); w,_=wire(cq,f['profile'],pl);shape=cq.Solid.extrudeLinear(w,[],pl.zDir.multiply(f['length_m']*1000))
    elif k=='revolve':
        w,_=wire(cq,f['profile'],plane(cq,'z',[0,0,0]))
        from OCP.BRepBndLib import BRepBndLib
        from OCP.Bnd import Bnd_Box
        b=Bnd_Box(); BRepBndLib.AddOptimal_s(w.wrapped,b,False,False)
        if b.Get()[0]<-1e-7: raise ValueError('revolve sketch crosses the radial axis')
        shape=cq.Solid.revolve(w,[],f['angle_deg'],(0,0,0),(0,1,0)).translate(tuple(np.array(f['origin_m'])*1000))
    else:
        pts=[cq.Vector(*(np.array(p)*1000)) for p in f['path_m']]
        path=cq.Edge.makeLine(*pts) if f['path_kind']=='line' else cq.Edge.makeSpline(pts)
        normal=path.tangentAt(0); axes=np.eye(3); a=axes[np.argmin(np.abs(axes@np.array(normal.toTuple())))]
        pl=cq.Plane(pts[0],xDir=tuple(a),normal=normal)
        w,_=wire(cq,f['profile'],pl);shape=cq.Solid.sweep(w,[],path,makeSolid=True,isFrenet=False)
    return sb.solid_gate(shape.clean())



def edge_inventory(s, prefix, versions):
    """Geometry-derived, stage-scoped selectors; not persistent topology names."""
    edges=s.Edges()
    if len(edges)>128: raise ValueError('edge inventory exceeds 128-edge budget')
    entries=[]; lookup={}
    for e in edges:
        pts=[[round(float(x)/1000,9) for x in e.positionAt(t).toTuple()] for t in (0,.25,.5,.75,1)]
        pts=min(pts,pts[::-1])
        # Normalize signed zero before hashing.
        pts=[[x if x else 0.0 for x in p] for p in pts]
        d=dict(curve_type=e.geomType(),length_m=round(e.Length()/1000,9),samples_m=pts)
        key=rt.sha(rt.encode(d));lookup.setdefault(key,[]).append(e)
        entries.append(dict(edge_id=key,**d))
    entries.sort(key=lambda d:d['edge_id'])
    stage=rt.sha(rt.encode(dict(prefix=prefix,versions=versions,edges=entries)))
    for d in entries: d['selectable']=len(lookup[d['edge_id']])==1
    return dict(stage_sha256=stage,edges=entries,units='m',scope='Stage-scoped geometry selectors; inspect again after upstream edits. Coincident descriptors are ambiguous.'),lookup

class AdvancedBackend(sb.SolidBackend):
    def capabilities(self):
        return dict(backend='CadQuery/OCP',versions=self.versions,units='m',axes='Y up',operations=['advanced_capabilities','inspect_sketch','inspect_feature_model','inspect_feature_edges','inspect_feature_faces','inspect_section','measure_material_line','diagnose_step']+(['export_feature_model'] if self.runtime.workspace is not None else []),scope='Closed planar sketches, multi-section loft, line/spline sweep, revolve around Y, extrusion and sequential single-solid Boolean operations and stage-guarded selective edge finishes, solid offsets, hollowing, face/section inspection, material-line measurements and STEP diagnostics. No constraint solver or guided loft.')
    def sketch(self,p):
        p=profile(p)
        try:
            w,f=wire(self.cq,p,plane(self.cq,'z',[0,0,0]))
            return dict(profile=p,closed=True,valid=True,area_m2=f.Area()/1e6,perimeter_m=w.Length()/1000,edges=len(w.Edges()),recipe_sha256=rt.sha(rt.encode(p)))
        except (self.failure,ValueError,RuntimeError) as exc: raise ValueError('invalid sketch: '+str(exc)) from exc
    def build(self,recipe):
        r=normalize(recipe)
        try:
            s=make(self.cq,r['base']); history=[{'operation':'base','feature':r['base']['kind'],**sb.summary(s)}]
            prefix=dict(base=r['base'],operations=[])
            for op in r['operations']:
                if op['operation'] in ('offset','hollow'):
                    s,entry=st.apply(self.cq,s,op,prefix,self.versions);history.append(entry);prefix['operations'].append(op);continue
                if op['operation'] in ('fillet','chamfer'):
                    inv,lookup=edge_inventory(s,prefix,self.versions)
                    if inv['stage_sha256']!=op['stage_sha256']: raise ValueError('stale edge selection: inspect the preceding feature stage again')
                    if any(len(lookup.get(i,[]))!=1 for i in op['edge_ids']): raise ValueError('unknown or ambiguous edge selection')
                    chosen=[lookup[i][0] for i in op['edge_ids']]; before=s.Volume()
                    size=op['size_m']*1000
                    from OCP.StdFail import StdFail_NotDone
                    try:
                        candidate=s.fillet(size,chosen) if op["operation"]=="fillet" else s.chamfer(size,None,chosen)
                    except StdFail_NotDone as exc:
                        raise ValueError("edge finishing failed; reduce size or revise selection") from exc
                    s=sb.solid_gate(candidate.clean())
                    history.append(dict(operation=op['operation'],selected_edge_ids=op['edge_ids'],size_m=op['size_m'],volume_delta_m3=(s.Volume()-before)/1e9,**sb.summary(s)))
                    prefix['operations'].append(op)
                    continue
                other=make(self.cq,op['feature']); before=s.Volume()
                s=sb.solid_gate({'union':s.fuse,'subtract':s.cut,'intersect':s.intersect}[op['operation']](other).clean()); delta=s.Volume()-before
                if (op['operation']=='union' and delta<-max(1e-6,before*1e-9)) or (op['operation']!='union' and delta>max(1e-6,before*1e-9)): raise ValueError('Boolean volume monotonicity failed')
                history.append(dict(operation=op['operation'],feature=op['feature']['kind'],volume_delta_m3=delta/1e9,**sb.summary(s)))
                prefix['operations'].append(op)
            m,stats,err,collapsed=sb.tessellate(s,r['mesh_tolerance_m'])
            report=dict(backend='CadQuery/OCP',versions=self.versions,algorithm='advanced-feature-model/v1',recipe=r,recipe_sha256=rt.sha(rt.encode(r)),units='m',axes='Y up',solid=sb.summary(s),history=history,mesh=stats,mesh_relative_volume_error=err,collapsed_tessellation_triangles_removed=collapsed,geometry_sha256=rt.sha(rt.canonical(m)),scope='Single valid B-rep solid and indexed mesh checks; no general self-intersection or fabrication certification.')
            return r,s,m,report
        except (self.failure,ValueError,RuntimeError) as exc: raise ValueError('advanced modeling rejected: '+str(exc)) from exc
    def call(self,name,args):
        if name=='advanced_capabilities': rt.obj_keys(args,());return self.capabilities()
        if name=='inspect_sketch': rt.obj_keys(args,('profile',),('profile',));return self.sketch(args['profile'])
        if name=='inspect_feature_edges':
            rt.obj_keys(args,('recipe',),('recipe',));r,s,_,report=self.build(args['recipe']);inv,_=edge_inventory(s,dict(base=r['base'],operations=r['operations']),self.versions);return {**inv,'recipe_sha256':report['recipe_sha256']}
        if name in ('inspect_feature_faces','inspect_section','measure_material_line','diagnose_step'):
            try:
                if name=='inspect_feature_faces':
                    rt.obj_keys(args,('recipe',),('recipe',));r,s,_,report=self.build(args['recipe']);inv,_=st.face_inventory(s,dict(base=r['base'],operations=r['operations']),self.versions);return {**inv,'recipe_sha256':report['recipe_sha256']}
                if name=='inspect_section':
                    rt.obj_keys(args,('recipe','axis','station_m'),('recipe','axis','station_m'));return st.section(self.cq,self.build(args['recipe'])[1],args['axis'],args['station_m'])
                if name=='measure_material_line':
                    rt.obj_keys(args,('recipe','origin_m','direction'),('recipe','origin_m','direction'));return st.material_intervals(self.build(args['recipe'])[1],args['origin_m'],args['direction'])
                if name=='diagnose_step':
                    rt.obj_keys(args,('recipe',),('recipe',));return st.step_diagnostic(self.cq,self.build(args['recipe'])[1])
            except self.failure as exc:
                raise ValueError('surface inspection rejected: '+str(exc)) from exc
        if name=='inspect_feature_model': rt.obj_keys(args,('recipe',),('recipe',));return self.build(args['recipe'])[3]
        if name=='export_feature_model': rt.obj_keys(args,('recipe','formats'),('recipe','formats'));return self.export(args['recipe'],args['formats'])
        raise ValueError('unknown advanced operation')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('operation',choices=['advanced_capabilities','inspect_sketch','inspect_feature_model','inspect_feature_edges','inspect_feature_faces','inspect_section','measure_material_line','diagnose_step','export_feature_model']);p.add_argument('--workspace');a=p.parse_args()
    try:
        raw=sys.stdin.buffer.read(rt.MAX_REQUEST+1);q=AdvancedBackend(rt.Runtime(a.workspace)).call(a.operation,rt.decode(raw) if raw.strip() else {});print(json.dumps(q,indent=2,allow_nan=False));return 0
    except (ValueError,OSError,RuntimeError,OverflowError,TypeError,RecursionError) as e:
        print(json.dumps({'status':'blocked','reason':str(e)}));return 1

if __name__=='__main__':sys.exit(main())
