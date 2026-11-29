"""Headless skeletal authoring and rigid-transform skinning for organic meshes.

Metres, Y up, +Z forward. Quaternions use (w,x,y,z). Rest joint axes align
with world axes; pose rotations are relative to parent rest-aligned axes.
"""
from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_mesh import Mesh


@dataclass(frozen=True)
class Skeleton:
    names: tuple[str, ...]
    parents: tuple[int, ...]
    pivots: np.ndarray


def _check_rig(rig):
    n = len(rig.names)
    if (not 1 <= n <= 64 or len(set(rig.names)) != n or len(rig.parents) != n
            or rig.pivots.shape != (n, 3) or not np.isfinite(rig.pivots).all()
            or rig.parents[0] != -1
            or any(type(p) is not int or not 0 <= p < i
                   for i, p in enumerate(rig.parents[1:], 1))):
        raise ValueError("invalid parent-ordered skeleton")


def mannequin_skeleton(body):
    """Reuse the 16 joint landmarks from organic_anatomy.mannequin."""
    names = ["pelvis", "chest", "neck", "head"]
    parents = [-1, 0, 1, 2]
    for side in ("r", "l"):
        start = len(names)
        names += [j + "_" + side for j in
                  ("hip", "knee", "ankle", "shoulder", "elbow", "wrist")]
        parents += [0, start, start+1, 1, start+3, start+4]
    rig = Skeleton(tuple(names), tuple(parents),
                   np.array([body.landmarks[n] for n in names], dtype=np.float64))
    _check_rig(rig)
    return rig


def axis_angle(axis, radians):
    a = np.asarray(axis, dtype=np.float64)
    if (a.shape != (3,) or not np.isfinite(a).all()
            or not np.isfinite(radians) or np.linalg.norm(a) < 1e-12):
        raise ValueError("invalid axis angle")
    a = a / np.linalg.norm(a)
    return np.r_[np.cos(radians/2), a*np.sin(radians/2)]


def _mul(a, b):
    w = a[..., 0]*b[..., 0] - np.sum(a[..., 1:]*b[..., 1:], axis=-1)
    v = (a[..., :1]*b[..., 1:] + b[..., :1]*a[..., 1:]
         + np.cross(a[..., 1:], b[..., 1:]))
    return np.concatenate((w[..., None], v), axis=-1)


def _conj(q):
    return q * np.array([1., -1., -1., -1.])


def _rotate(q, v):
    t = 2*np.cross(q[..., 1:], v)
    return v + q[..., :1]*t + np.cross(q[..., 1:], t)


def pose_transforms(rig, rotations=None, root_translation=(0., 0., 0.)):
    """Return unit rotations and translations mapping rest points to pose.

    Each child inherits its parent's rigid motion; unknown joints are refused.
    No scaling, joint limits, inverse kinematics or physics.
    """
    _check_rig(rig)
    rotations = {} if rotations is None else rotations
    if set(rotations) - set(rig.names):
        raise ValueError("unknown pose joint")
    root = np.asarray(root_translation, dtype=np.float64)
    if root.shape != (3,) or not np.isfinite(root).all():
        raise ValueError("invalid root translation")
    q = np.zeros((len(rig.names), 4))
    t = np.zeros_like(rig.pivots, dtype=np.float64)
    for i, name in enumerate(rig.names):
        local = np.asarray(rotations.get(name, (1., 0., 0., 0.)), dtype=np.float64)
        if (local.shape != (4,) or not np.isfinite(local).all()
                or not np.isclose(np.linalg.norm(local), 1, atol=1e-10, rtol=0)):
            raise ValueError("pose quaternion must have unit length")
        local = local/np.linalg.norm(local)
        p = rig.parents[i]
        pivot = rig.pivots[i]
        if p == -1:
            q[i] = local
            moved = pivot + root
        else:
            q[i] = _mul(q[p], local)
            moved = _rotate(q[p], pivot) + t[p]
        q[i] /= np.linalg.norm(q[i])
        t[i] = moved - _rotate(q[i], pivot)
    return q, t


def part_weights(rig, name, vertices, *, blend_fraction=.25):
    """Automatic part-aware weights for the mannequin's named meshes.

    Limb weights blend along Y around the knee/elbow; trunk and extremities
    have single-bone bindings. Explicit part selection prevents opposite-limb
    influences. This is not a general-purpose automatic rigging solver.
    """
    _check_rig(rig)
    v = np.asarray(vertices, dtype=np.float64)
    if (v.ndim != 2 or v.shape[1] != 3 or not np.isfinite(v).all()
            or not np.isfinite(blend_fraction) or not .05 <= blend_fraction <= .45):
        raise ValueError("invalid vertices or blend width")
    w = np.zeros((len(v), len(rig.names)))
    fixed = {"pelvis":"pelvis", "torso":"chest", "neck":"neck", "head":"head"}
    for side in ("r", "l"):
        fixed["hand_"+side] = "wrist_"+side
        fixed["foot_"+side] = "ankle_"+side
    if name in fixed:
        w[:, rig.names.index(fixed[name])] = 1
        return w
    if name not in ("arm_r", "arm_l", "leg_r", "leg_l"):
        raise ValueError("unrecognized mannequin part")
    side = name[-1]
    keys = ("shoulder", "elbow", "wrist") if name.startswith("arm") else ("hip", "knee", "ankle")
    a, b, c = [rig.names.index(k+"_"+side) for k in keys]
    width = blend_fraction * min(rig.pivots[a, 1]-rig.pivots[b, 1],
                                 rig.pivots[b, 1]-rig.pivots[c, 1])
    if width <= 0:
        raise ValueError("invalid limb landmarks")
    u = np.clip((v[:, 1]-rig.pivots[b, 1]+width)/(2*width), 0, 1)
    w[:, a] = u*u*(3-2*u)
    w[:, b] = 1-w[:, a]
    return w


def skin(vertices, weights, transforms, *, method="dual_quaternion"):
    """Skin points using linear blending or normalized dual-quaternion blending.

    Dual-quaternion blending handles only rigid transforms. Quaternion signs
    are aligned per vertex to its largest-weight influence. No guarantee of
    anatomical volume preservation, collision freedom or muscle simulation.
    """
    v = np.asarray(vertices, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    q, t = (np.asarray(a, dtype=np.float64) for a in transforms)
    if (v.ndim != 2 or v.shape[1] != 3 or q.ndim != 2 or q.shape[1] != 4
            or not 1 <= len(q) <= 64 or t.shape != (len(q), 3)
            or w.shape != (len(v), len(q)) or not all(np.isfinite(a).all() for a in (v,w,q,t))
            or np.any(w < 0) or not np.allclose(w.sum(axis=1), 1, atol=1e-10, rtol=0)
            or not np.allclose(np.linalg.norm(q, axis=1), 1, atol=1e-10, rtol=0)):
        raise ValueError("invalid skinning inputs")
    if method == "linear":
        result = np.zeros_like(v)
        for i in range(len(q)):
            mask = w[:, i] > 0
            result[mask] += w[mask, i, None]*(_rotate(q[i], v[mask])+t[i])
        return result
    if method != "dual_quaternion":
        raise ValueError("unknown skinning method")
    dual = .5*_mul(np.column_stack((np.zeros(len(t)), t)), q)
    reference = q[np.argmax(w, axis=1)]
    signs = np.where(reference @ q.T < 0, -1., 1.)
    signed = w*signs
    real = signed @ q
    d = signed @ dual
    norm = np.linalg.norm(real, axis=1, keepdims=True)
    if np.any(norm < 1e-10):
        raise ValueError("singular quaternion blend")
    real = real/norm
    d = d/norm
    d -= np.sum(real*d, axis=1, keepdims=True)*real
    translation = 2*_mul(d, _conj(real))[:, 1:]
    return _rotate(real, v)+translation


def deform_body(body, rig, transforms, *, method="dual_quaternion"):
    """Return independent posed meshes. Shared rest meshes remain unchanged."""
    return {name: Mesh(skin(mesh.vertices, part_weights(rig, name, mesh.vertices),
                            transforms, method=method), mesh.faces.copy())
            for name, mesh in body.parts.items()}
