"""Offline normalized Boolean cache experiment. Units mm, uniform positive scale."""
import json, math, time, statistics, hashlib, pathlib, sys, platform
from dataclasses import dataclass
import numpy as np
import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN
ROOT=pathlib.Path(__file__).parent
RECIPE={'units':'mm','box_a':[0,0,0,8,6,4],'box_b':[6,1,0,4,4,4],'holes':[[2,2,.65],[5,4,.8],[8,3,.55]],'clip':[-1,-1,.5,12,8,3]}
EXACT=[224,224-4*math.pi*sum(r*r for x,y,r in RECIPE['holes'])];EXACT.append(EXACT[1]*.75)

def build(s):
    def box(v):return cq.Solid.makeBox(*(s*x for x in v[3:]),cq.Vector(*(s*x for x in v[:3])))
    a,b=map(box,(RECIPE['box_a'],RECIPE['box_b']))
    u=a.fuse(b).clean()
    d=u.cut(*[cq.Solid.makeCylinder(s*r,s*6,cq.Vector(s*x,s*y,-s)) for x,y,r in RECIPE['holes']]).clean()
    i=d.intersect(box(RECIPE['clip'])).clean()
    return u,d,i

def analytic(p):
    x,y,z=p.T
    u=(((x>0)&(x<8)&(y>0)&(y<6))|((x>6)&(x<10)&(y>1)&(y<5)))&(z>0)&(z<4)
    d=u.copy()
    for a,b,r in RECIPE['holes']:d &= ((x-a)**2+(y-b)**2>r*r)
    return np.array([u,d,d&(z>.5)&(z<3.5)])

def classify(shape,points,tol):
    c=BRepClass3d_SolidClassifier(shape.wrapped)
    ans=[]
    for p in points:
        c.Perform(gp_Pnt(*map(float,p)),tol)
        ans.append(c.State()==TopAbs_IN)
    return np.array(ans)

@dataclass(frozen=True,slots=True)
class View:
    definition: tuple
    scale: float
    def __post_init__(self):
        if not math.isfinite(self.scale) or self.scale<=0:raise ValueError('positive finite scale required')
    def volume(self):return self.definition[1]*self.scale**3
    def contains(self,p):return classify(self.definition[0],np.asarray(p)/self.scale,1e-8)

# Each definition is an unchanged BREP reference and cached volume; no mesh.
def audit(shapes,s,pts,expected):
    results=[]
    for j,shape in enumerate(shapes):
        try:
            vol=shape.Volume()/s**3
            valid=shape.isValid() and len(shape.Solids())==1
            err=abs(vol-EXACT[j])/EXACT[j]
            match=int(np.sum(classify(shape,pts*s,max(1e-12,1e-8*s))!=expected[j])) if valid else None
            results.append(dict(valid=valid,faces=len(shape.Faces()),normalized_volume=vol,relative_error=err,membership_mismatches=match,pass_gate=bool(valid and err<1e-7 and match==0)))
        except Exception as e:results.append(dict(pass_gate=False,error=str(e)[:500]))
    return results

def timed(fn,n):
    times=[];out=None
    for _ in range(n):
        t=time.perf_counter_ns();out=fn();times.append(time.perf_counter_ns()-t)
    return out,statistics.median(times)/1e6

def main():
    rng=np.random.default_rng(241226)
    pts=rng.uniform([-1,-1,-1],[11,7,5],(256,3)); expected=analytic(pts)
    shapes,build_ms=timed(lambda:build(1),5)
    base=audit(shapes,1,pts,expected);assert all(x['pass_gate'] for x in base)
    defs=tuple((sh,sh.Volume()) for sh in shapes)
    shapes[-1].exportBrep(str(ROOT/'normalized_part.brep'));cq.exporters.export(shapes[-1],str(ROOT/'normalized_part.step'))
    reopened=cq.Shape.importBrep(str(ROOT/'normalized_part.brep'));assert reopened.isValid() and abs(reopened.Volume()-EXACT[-1])<1e-9
    rows=[]
    for k in range(-9,10):
        s=10.**k
        # Batch timings amortize the timer; compare medians, not hard real-time guarantees.
        batch=10000
        def loop():
            for _ in range(batch): views=tuple(View(d,s) for d in defs)
            return views
        views,ms=timed(loop,5)
        cached=[]
        for j,v in enumerate(views):
            err=abs(v.volume()/s**3-EXACT[j])/EXACT[j]
            mismatch=int(np.sum(v.contains(pts*s)!=expected[j]))
            cached.append(dict(relative_error=err,membership_mismatches=mismatch,shared_definition=v.definition is defs[j],pass_gate=bool(err<1e-7 and mismatch==0)))
        try:
            direct,t=timed(lambda:build(s),3); raw=audit(direct,s,pts,expected)
            direct_result={'build_ms':t,'stages':raw,'pass_gate':all(x['pass_gate'] for x in raw)}
        except Exception as e:direct_result={'pass_gate':False,'error':str(e)[:500]}
        try:
            material,t=timed(lambda:tuple(sh.scale(s) for sh in shapes),3); ma=audit(material,s,pts,expected)
            material_result={'transform_ms':t,'stages':ma,'pass_gate':all(x['pass_gate'] for x in ma)}
        except Exception as e:material_result={'pass_gate':False,'error':str(e)[:500]}
        # Inscribed full circle segment count for a representative 0.8 mm normalized hole.
        # Stable identity arccos(1-x)=2 asin(sqrt(x/2)); min 3 sides.
        def seg(radius,eps):return max(3, math.ceil(math.pi/(2*math.asin(math.sqrt(min(1,eps/(2*radius)))))))
        row=dict(exponent=k,scale=s,view_us=ms*1000/batch,cached=cached,direct=direct_result,materialized=material_result,segments_absolute_10um=seg(.8*s,.01),segments_relative_1pct=seg(.8*s,.008*s))
        rows.append(row); print(k, 'cached',all(x['pass_gate'] for x in cached),'direct',direct_result['pass_gate'],'materialized',material_result['pass_gate'],flush=True)
    out=dict(environment={'python':sys.version,'cadquery':cq.__version__,'platform':platform.platform()},recipe=RECIPE,exact_normalized_volumes=EXACT,normalized_build_ms=build_ms,normalized_base=base,points_per_stage=len(pts),rows=rows,brep_bytes=(ROOT/'normalized_part.brep').stat().st_size,step_bytes=(ROOT/'normalized_part.step').stat().st_size)
    (ROOT/'results.json').write_text(json.dumps(out,indent=2,allow_nan=False))
    (ROOT/'recipe.json').write_text(json.dumps(RECIPE,indent=2))
    assert all(c['pass_gate'] for r in rows for c in r['cached'])
if __name__=='__main__':main()
