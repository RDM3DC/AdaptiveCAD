"""Path tubes, stitch dashes and loft garment seams.

Geometry authoring tools, not a cloth simulation. Metres, Y up. Tubes are
capped; self-intersections at sharp bends or overlapping paths are possible.
"""
from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_character import Character, CharacterPart
from adaptivecad.organic_mesh import profile_loft
from adaptivecad.organic_sampling import TexturedMesh, loft_uv
from adaptivecad.organic_skinning import part_weights


@dataclass(frozen=True)
class StitchResult:
    mesh: TexturedMesh
    intervals: np.ndarray


def _path(points):
    p = np.asarray(points, dtype=float)
    if (p.ndim != 2 or p.shape[1] != 3 or not 2 <= len(p) <= 256
            or not np.isfinite(p).all() or np.max(np.abs(p)) > 1000):
        raise ValueError("expected 2..256 finite path points")
    delta = np.diff(p, axis=0)
    lengths = np.linalg.norm(delta, axis=1)
    if np.any(lengths <= 1e-6):
        raise ValueError("path segments must exceed one micrometre")
    return p, np.r_[0., np.cumsum(lengths)], delta / lengths[:, None]


def path_tube(points, *, radius=.001, sides=8):
    """Sweep a circular section along a polyline with projected frames.

    Source topology is a closed loft; UV seams and cap rims are duplicated.
    At corners the ring plane bisects adjacent tangents. This does not
    certify an embedded surface or exact clearance from other meshes.
    """
    p, arc, directions = _path(points)
    if (not np.isfinite(radius) or not 1e-5 <= radius <= .1
            or type(sides) is not int or not 8 <= sides <= 64):
        raise ValueError("invalid tube radius or side count")
    middle = directions[:-1] + directions[1:]
    norms = np.linalg.norm(middle, axis=1)
    if np.any(norms < .1):
        raise ValueError("path reversal is unsupported")
    tangent = np.vstack((directions[0], middle / norms[:, None], directions[-1]))
    # Start with the world axis least aligned with the tangent.
    u = np.eye(3)[np.argmin(abs(tangent[0]))]
    frames = []
    for t in tangent:
        u = u - np.dot(u, t) * t
        length = np.linalg.norm(u)
        if length < 1e-8:
            raise ValueError("degenerate projected path frame")
        u = u / length
        frames.append(np.stack((u, t, np.cross(u, t)), axis=1))
    rows = np.column_stack((arc, np.zeros((len(p), 2)),
                            np.full((len(p), 2), radius), np.full(len(p), 2.)))
    m = loft_uv(profile_loft(rows, sides=sides, steps=1), sides)
    source = m.source_indices
    ring = np.minimum(source // sides, len(p)-1)
    ring[source == len(p)*sides] = 0
    ring[source == len(p)*sides+1] = len(p)-1
    local = m.vertices.copy()
    local[:, 1] -= arc[ring]
    vertices = p[ring] + np.einsum("nij,nj->ni", np.asarray(frames)[ring], local)
    return TexturedMesh(vertices, m.faces.copy(), m.uv.copy(), source.copy())


def _merge(meshes):
    if not meshes:
        raise ValueError("at least one tube required")
    v, f, uv, src = [], [], [], []
    offset = source_offset = 0
    for m in meshes:
        v.append(m.vertices)
        f.append(m.faces + offset)
        uv.append(m.uv)
        src.append(m.source_indices + source_offset)
        offset += len(m.vertices)
        source_offset += int(m.source_indices.max()) + 1
    return TexturedMesh(np.concatenate(v), np.concatenate(f),
                        np.concatenate(uv), np.concatenate(src))


def stitch_dashes(points, *, spacing=.009, length=.004, radius=.0006, sides=8):
    """Place centered short tubes at uniform arc-length intervals.

    A dash crossing a path corner preserves that corner. Dashes are separate
    capped pieces; the interval list records their exact source arclengths.
    """
    p, arc, _ = _path(points)
    if (not np.isfinite([spacing,length]).all()
            or not 0.0001 <= length <= spacing or spacing > .2):
        raise ValueError("invalid stitch spacing or length")
    count = int(np.floor(arc[-1] / spacing))
    if not 1 <= count <= 256:
        raise ValueError("stitch count outside 1..256")
    centers = (np.arange(count) + .5)*spacing + (arc[-1]-count*spacing)/2
    intervals = np.column_stack((centers-length/2, centers+length/2))
    tubes = []
    for start,end in intervals:
        samples = np.r_[start, arc[(arc>start+1e-6)&(arc<end-1e-6)], end]
        xyz = np.column_stack([np.interp(samples,arc,p[:,i]) for i in range(3)])
        tubes.append(path_tube(xyz,radius=radius,sides=sides))
    return StitchResult(_merge(tubes), intervals)


def add_garment_seams(character, *, lod="mid", stitches=True):
    """Add one longitudinal seam to each arm/leg of the named mannequin.

    Derive path from the welded rest ring, offset 1.2mm radially, and use
    the same limb-weight function as the body. This is not a guarantee of
    clearance after bending. Original parts and skeleton remain shared.
    """
    if lod not in ("far","mid","near") or type(stitches) is not bool:
        raise ValueError("invalid seam options")
    sides = {"far":16,"mid":32,"near":64}[lod]
    parts = dict(character.parts)
    for name in ("arm_r","arm_l","leg_r","leg_l"):
        m = parts[name].mesh
        _, first = np.unique(m.source_indices,return_index=True)
        welded = m.vertices[first]
        if (len(welded)-2)%sides:
            raise ValueError("expected canonical garment LOD")
        rings = welded[:-2].reshape(-1,sides,3)
        i = 0
        center = (rings[:,i]+rings[:,i+sides//2])/2
        radial = rings[:,i]-center
        radial /= np.linalg.norm(radial,axis=1,keepdims=True)
        path = rings[:,i] + .0012*radial
        seam = path_tube(path,radius=.001,sides=8)
        weights = part_weights(character.skeleton,name,seam.vertices)
        parts["seam_"+name] = CharacterPart(seam,weights,"boot")
        if stitches:
            thread = stitch_dashes(path+.001*radial,spacing=.018 if lod=="far" else .009)
            weights = part_weights(character.skeleton,name,thread.mesh.vertices)
            parts["stitch_"+name] = CharacterPart(thread.mesh,weights,"gear")
    return Character(parts,character.skeleton)
