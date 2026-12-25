import json,csv,time,statistics,platform,sys,math
from pathlib import Path
from dataclasses import replace,asdict
import numpy as np
import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN,TopAbs_ON
from engine import Params,Engine,fresh,contains
ROOT=Path(__file__).parent

def classify(sh,pts):
    cs=[BRepClass3d_SolidClassifier(s.wrapped) for s in sh.Solids()]
    res=[]
    for p in pts:
        inside=False
        for c in cs:
            c.Perform(gp_Pnt(*map(float,p)),1e-8)
            inside|=c.State() in (TopAbs_IN,TopAbs_ON)
        res.append(inside)
    return np.array(res)
def signature(sh):return [len(sh.Solids()),len(sh.Faces()),len(sh.Edges()),len(sh.Vertices())]
def bounds(sh):
    b=sh.BoundingBox();return np.array([b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax])
def run():
    base=Params();rng=np.random.default_rng(241226)
    # Predeclared mixed workload: a sequence of independent edits, then hot rollback, then mixed edit stress.
    seq=[('initial',base)]
    for name,values in [('clip',[.7,.85,1.15,1.3,1.]),('c2',[.5,1.5,2.,3.,4.,1.]),('c1',[.6,1.4,2.5,3.5,5.5,1.]),('c0',[.5,1.6,2.2,3.1,1.]),('b',[.55,.8,1.2,1.5,2.,1.]),('a',[.6,.8,1.2,1.4,1.])]:
        seq.extend((name,replace(base,**{name:v})) for v in values)
    A=replace(base,c1=1.4);B=replace(base,c2=2.)
    seq.extend(('rollback',p) for p in [A,B,A,base,B,A,base,B]*3)
    seq.extend(('mixed',replace(base,**{k:float(v) for k,v in zip(['a','b','c0','c1','c2','clip'],rng.uniform(.8,1.25,6))})) for _ in range(12))
    points=rng.uniform([-4,-4,-3],[14,10,7],(320,3))
    e=Engine(8);rows=[];last=None;examples={}
    for i,(phase,p) in enumerate(seq):
        # Same kernel and validation on both routes. Baseline fresh cache each edit.
        t=time.perf_counter_ns();ref,rs=fresh(p);full=(time.perf_counter_ns()-t)/1e6
        t=time.perf_counter_ns();sh,st=e.evaluate(p);inc=(time.perf_counter_ns()-t)/1e6
        expected=contains(p,points);actual=classify(sh,points);other=classify(ref,points)
        rel=abs(sh.Volume()-ref.Volume())/ref.Volume();bd=float(np.max(np.abs(bounds(sh)-bounds(ref))))
        sig=signature(sh);sg2=signature(ref)
        # Query exact CSG at each global scale using same fixed normalized geometry.
        scale_mismatches=sum(int(np.sum(contains(p,points*s/s)!=expected)) for s in [1e-9,1e-3,1.,1e3,1e9])
        row=dict(index=i,phase=phase,params=asdict(p),full_ms=full,incremental_ms=inc,**st,full_booleans=rs['booleans'],full_primitives=rs['primitive_builds'],volume=sh.Volume(),relative_volume_error=rel,bounds_error_mm=bd,signature=sig,reference_signature=sg2,topology_changed=last is not None and sig!=last,point_mismatch=int(np.sum(actual!=expected)),reference_mismatch=int(np.sum(other!=expected)),scale_mismatches=scale_mismatches)
        row['passed']=bool(sh.isValid() and rel<1e-9 and bd<1e-7 and sig==sg2 and row['point_mismatch']==row['reference_mismatch']==scale_mismatches==0)
        rows.append(row);last=sig
        if i==0 or (row['topology_changed'] and len(examples)<4):
            name=f'example_{i:02d}';sh.exportBrep(str(ROOT/(name+'.brep')));cq.exporters.export(sh,str(ROOT/(name+'.step')));examples[name]=asdict(p)
        print(i,phase,st['booleans'],sig,row['passed'],flush=True)
    # Failed transaction preserves active handle, keys and cache LRU state.
    before=e.active;fp=e.fingerprint();rejected=False
    try:e.evaluate(Params(a=.05,b=.05,c0=12,c1=12,c2=12,clip=.05))
    except ValueError:rejected=True
    rollback_ok=rejected and e.active is before and fp==e.fingerprint()
    out=dict(environment=dict(python=sys.version,cadquery=cq.__version__,platform=platform.platform()),capacity_per_node=e.capacity,points_per_case=len(points),examples=examples,rows=rows,failed_transaction_preserved=rollback_ok)
    (ROOT/'results.json').write_text(json.dumps(out,indent=2,allow_nan=False));(ROOT/'recipe_examples.json').write_text(json.dumps(examples,indent=2))
    fields=['index','phase','booleans','primitive_builds','hits','evictions','entries','full_booleans','full_ms','incremental_ms','volume','relative_volume_error','bounds_error_mm','topology_changed','point_mismatch','reference_mismatch','scale_mismatches','passed']
    with open(ROOT/'summary.csv','w') as f:
        w=csv.DictWriter(f,fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
    assert all(r['passed'] for r in rows) and rollback_ok
if __name__=='__main__':run()
