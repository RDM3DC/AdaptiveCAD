"""Adaptive sampling of organic lofts and seam-safe texture coordinates.

Headless tools: one ring resolution per loft, adaptive axial station density.
No remeshing of arbitrary triangle meshes or certified Hausdorff bound.
"""
from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_mesh import Mesh, profile_loft


@dataclass(frozen=True)
class TexturedMesh:
    vertices: np.ndarray
    faces: np.ndarray
    uv: np.ndarray
    source_indices: np.ndarray


@dataclass(frozen=True)
class SampledLoft:
    mesh: Mesh
    stations: np.ndarray
    sides: int
    estimated_error: float


def adaptive_loft(sections, *, tolerance=.001, sides=64, max_depth=8):
    """Subdivide each profile interval using a sampled chord-error estimator.

    The smoothstep cross-section parameterization matches profile_loft.
    Compare quarter, midpoint and three-quarter ring samples to linear
    interpolation of endpoint vertices. Original sections are retained.
    Tolerance applies to sampled axial interpolation only, not angular
    polygon approximation or arbitrary surface-to-mesh distance.
    """
    # Reuse existing validation for section geometry and side count.
    profile_loft(sections, sides=sides, steps=1)
    s = np.asarray(sections, dtype=np.float64)
    if (not np.isfinite(tolerance) or not 1e-6 <= tolerance <= 1.
            or type(max_depth) is not int or not 0 <= max_depth <= 12):
        raise ValueError("invalid adaptive sampling settings")
    theta = np.arange(sides, dtype=np.float64)*2*np.pi/sides
    ct, st = np.cos(theta), np.sin(theta)

    def ring(a,b,t):
        row = a+(b-a)*(t*t*(3-2*t))
        row[0] = a[0]+(b[0]-a[0])*t
        y,x,z,rx,rz,p = row
        norm = (np.abs(ct)**p+np.abs(st)**p)**(1/p)
        return np.column_stack((x+rx*ct/norm,np.full(sides,y),z+rz*st/norm))

    output = [ring(s[0],s[1],0)]
    worst = 0.
    def split(a,b,lo,hi,left,right,depth):
        nonlocal worst
        samples = []
        error = 0.
        for f in (.25,.5,.75):
            sample = ring(a,b,lo+(hi-lo)*f)
            error = max(error,float(np.linalg.norm(sample-(left+(right-left)*f),axis=1).max()))
            samples.append(sample)
        if error <= tolerance:
            if (len(output)+1)*sides+2 > 500_000:
                raise ValueError("adaptive vertex budget exceeded")
            worst = max(worst,error)
            output.append(right)
            return
        if depth == max_depth:
            raise ValueError("sampled tolerance not met at maximum depth")
        mid = (lo+hi)/2
        split(a,b,lo,mid,left,samples[1],depth+1)
        split(a,b,mid,hi,samples[1],right,depth+1)

    for a,b in zip(s[:-1],s[1:]):
        split(a,b,0.,1.,output[-1],ring(a,b,1.),0)
    rings = len(output)
    xyz = np.concatenate(output,axis=0)
    a = np.arange((rings-1)*sides,dtype=np.int32).reshape(-1,sides)
    b = np.roll(a,-1,axis=1)
    c,d = b+sides,a+sides
    side = np.stack((a,d,c,a,c,b),axis=-1).reshape(-1,3)
    first = np.arange(sides,dtype=np.int32)
    last = first+(rings-1)*sides
    bottom = np.column_stack((np.full(sides,rings*sides),first,np.roll(first,-1)))
    top = np.column_stack((np.full(sides,rings*sides+1),np.roll(last,-1),last))
    caps = s[[0,-1]][:,[1,0,2]]
    mesh = Mesh(np.vstack((xyz,caps)),np.vstack((side,bottom,top)).astype(np.int32))
    return SampledLoft(mesh,np.array([r[0,1] for r in output]),sides,worst)


def loft_uv(mesh, sides):
    """Unwrap a profile_loft/adaptive_loft mesh into side and two cap islands.

    Side U follows the ring order and V follows axial height. Duplicate seam
    and cap rim vertices intentionally. source_indices maps each UV vertex
    back to the welded source, preserving deformation/weight correspondence.
    Texture coordinates are bottom-left, side island covers V=.5..1,
    bottom/top cap islands occupy separate quarters below it.
    """
    v,f = mesh.vertices,mesh.faces
    if type(sides) is not int or sides<8 or (len(v)-2)%sides:
        raise ValueError("invalid loft ring layout")
    rings = (len(v)-2)//sides
    if rings<2 or len(f)!=2*rings*sides or v.shape!=(rings*sides+2,3):
        raise ValueError("invalid loft topology")
    if not np.isfinite(v).all():
        raise ValueError("nonfinite loft")
    y = v[:rings*sides,1].reshape(rings,sides)
    if not np.allclose(y,y[:,:1],rtol=0,atol=1e-12) or np.any(np.diff(y[:,0])<=0):
        raise ValueError("expected ascending planar rings")
    # Refuse arbitrary topology rather than assuming index order.
    a = np.arange((rings-1)*sides,dtype=np.int32).reshape(-1,sides)
    b = np.roll(a,-1,axis=1)
    c,d = b+sides,a+sides
    first = np.arange(sides)
    last = first+(rings-1)*sides
    expected = np.vstack((np.stack((a,d,c,a,c,b),axis=-1).reshape(-1,3),
                          np.column_stack((np.full(sides,rings*sides),first,np.roll(first,-1))),
                          np.column_stack((np.full(sides,rings*sides+1),np.roll(last,-1),last))))
    if not np.array_equal(f,expected):
        raise ValueError("mesh must use canonical loft connectivity")
    source = np.arange(rings*sides,dtype=np.int32).reshape(rings,sides)
    source = np.column_stack((source,source[:,0])).ravel()
    u = np.linspace(0,1,sides+1)
    t = .5+.5*(y[:,0]-y[0,0])/(y[-1,0]-y[0,0])
    uv = np.column_stack((np.tile(u,rings),np.repeat(t,sides+1)))
    a = np.arange(rings*(sides+1),dtype=np.int32).reshape(rings,sides+1)[:-1,:-1]
    b,c,d = a+1,a+sides+2,a+sides+1
    faces = np.stack((a,d,c,a,c,b),axis=-1).reshape(-1,3)
    for k,rim in enumerate((first,last)):
        start = len(source)
        cap = rings*sides+k
        source = np.r_[source,rim,cap].astype(np.int32)
        radial = v[rim][:,[0,2]]-v[cap,[0,2]]
        scale = np.max(np.abs(radial))
        if scale<=0:
            raise ValueError("degenerate cap")
        center = np.array([.25+.5*k,.25])
        cap_uv = center+.22*radial/scale
        uv = np.vstack((uv,cap_uv,center))
        i = np.arange(sides,dtype=np.int32)+start
        j = np.roll(i,-1)
        idx = np.full(sides,start+sides)
        faces = np.vstack((faces,np.column_stack((idx,i,j) if k==0 else (idx,j,i))))
    return TexturedMesh(v[source].copy(),faces.astype(np.int32),uv,source)
