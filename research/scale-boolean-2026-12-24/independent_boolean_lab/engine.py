"""Normalized, dependency-keyed CSG DAG prototype. Offline CadQuery backend."""
from collections import OrderedDict
from dataclasses import dataclass, replace
import math
import cadquery as cq
import numpy as np

@dataclass(frozen=True)
class Params:
    # Each primitive scales independently around its fixed center.
    a: float=1.; b: float=1.; c0: float=1.; c1: float=1.; c2: float=1.; clip: float=1.
    def __post_init__(self):
        if not all(math.isfinite(x) and 0.05<=x<=12 for x in self.key()):
            raise ValueError('normalized operand scales must be in [0.05,12]')
    def key(self):return (self.a,self.b,self.c0,self.c1,self.c2,self.clip)
BOXES=((4.,3.,2.,8.,6.,4.),(8.,3.,2.,4.,4.,4.),(5.,3.,2.,12.,8.,3.))
HOLES=((2.,2.,.65),(5.,4.,.8),(8.,3.,.55))

def box(i,s):
    x,y,z,w,h,d=BOXES[i];w*=s;h*=s;d*=s
    return cq.Solid.makeBox(w,h,d,cq.Vector(x-w/2,y-h/2,z-d/2))
def hole(i,s):
    x,y,r=HOLES[i]
    return cq.Solid.makeCylinder(r*s,6*s,cq.Vector(x,y,2-3*s))

def contains(p,points):
    """Exact CSG membership away from boundaries; no BREP or tessellation."""
    xyz=np.asarray(points,dtype=float)
    def b(i,s):
        x,y,z,w,h,d=BOXES[i];return np.all(np.abs(xyz-[x,y,z])<np.array([w,h,d])*s/2,axis=-1)
    def h(i,s):
        x,y,r=HOLES[i];return ((xyz[...,0]-x)**2+(xyz[...,1]-y)**2<(r*s)**2)&(np.abs(xyz[...,2]-2)<3*s)
    return (b(0,p.a)|b(1,p.b))&~(h(0,p.c0)|h(1,p.c1)|h(2,p.c2))&b(2,p.clip)

@dataclass(frozen=True)
class Entry:
    key:tuple
    shape:object

class Engine:
    """Bounded per-node LRU; candidate cache published only after validation.
    Shape handles treated as read-only; sequential, not concurrent transaction.
    """
    def __init__(self,capacity=8):
        if capacity<1:raise ValueError('capacity')
        self.capacity=capacity;self.cache={};self.active=None;self.active_params=None
    def evaluate(self,p):
        if not isinstance(p,Params):raise TypeError('Params required')
        stage={n:OrderedDict(c) for n,c in self.cache.items()}
        stats={'primitive_builds':0,'booleans':0,'hits':0,'evictions':0,'rebuilt':[]}
        def node(name,key,fn,op=False):
            c=stage.setdefault(name,OrderedDict())
            if key in c:
                c.move_to_end(key);stats['hits']+=1;return c[key]
            shape=fn();e=Entry(key,shape);c[key]=e
            stats['booleans' if op else 'primitive_builds']+=1;stats['rebuilt'].append(name)
            if len(c)>self.capacity:c.popitem(last=False);stats['evictions']+=1
            return e
        def leaf(name,s,fn):return node(name,(name,s),fn)
        def op(name,a,b,fn):return node(name,(name,a.key,b.key),lambda:fn(a.shape,b.shape).clean(),True)
        a=leaf('a',p.a,lambda:box(0,p.a));b=leaf('b',p.b,lambda:box(1,p.b))
        c0=leaf('c0',p.c0,lambda:hole(0,p.c0));c1=leaf('c1',p.c1,lambda:hole(1,p.c1));c2=leaf('c2',p.c2,lambda:hole(2,p.c2));cl=leaf('clip',p.clip,lambda:box(2,p.clip))
        body=op('body',a,b,lambda a,b:a.fuse(b))
        cutters01=op('cutters01',c0,c1,lambda a,b:a.fuse(b))
        cutters=op('cutters',cutters01,c2,lambda a,b:a.fuse(b))
        cut=op('cut',body,cutters,lambda a,b:a.cut(b))
        final=op('final',cut,cl,lambda a,b:a.intersect(b))
        # Experimental lab accepts valid disconnected positive-volume solids; empty rejected by policy.
        sh=final.shape
        if not sh.isValid() or not sh.Solids() or sh.Volume()<=1e-10:raise ValueError('invalid or empty result; transaction rejected')
        self.cache=stage;self.active=final;self.active_params=p
        stats['entries']=sum(map(len,stage.values()))
        return sh,stats
    def rollback(self,p):return self.evaluate(p)
    def fingerprint(self):return tuple((n,tuple(c)) for n,c in self.cache.items())

def fresh(p):return Engine(1).evaluate(p)
