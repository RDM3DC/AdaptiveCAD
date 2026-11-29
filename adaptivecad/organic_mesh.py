"""Headless mesh modeling tools for organic assets (metres, Y up).

Independent of the analytic viewport and OCC. A loft is one indexed closed
surface, not a stack of intersecting primitives. No Boolean or rigging claims.
"""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Mesh:
    vertices: np.ndarray
    faces: np.ndarray


def profile_loft(sections, *, sides=48, steps=8, fold_amplitude=0.0,
                 fold_cycles=3, fold_lobes=5):
    """Build a capped multi-section superellipse loft.

    Sections are rows (y, center_x, center_z, radius_x, radius_z, power).
    Strictly increasing y, positive radii, power in [1, 8].
    Smoothstep interpolates adjacent parameters without overshoot. Each input
    station is sampled exactly in the unmodified loft. Optional bounded radial
    cloth detail changes radii, but vanishes at the two end caps.
    The output is triangulated, in metres; no UVs or normals are generated.
    """
    s = np.asarray(sections, dtype=np.float64)
    if s.ndim != 2 or s.shape[1] != 6 or not 2 <= len(s) <= 256:
        raise ValueError("expected 2-256 six-value sections")
    if (not np.isfinite(s).all() or np.any(np.abs(s) > 1e4)
            or np.any(np.diff(s[:, 0]) <= 1e-6)
            or np.any(s[:, 3:5] < 1e-5)
            or np.any((s[:, 5] < 1) | (s[:, 5] > 8))):
        raise ValueError("invalid section coordinates, radii or power")
    for value, lo, hi in ((sides, 8, 256), (steps, 1, 64),
                          (fold_cycles, 1, 32), (fold_lobes, 1, 32)):
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("invalid tessellation/fold count")
    if not np.isfinite(fold_amplitude) or not 0 <= fold_amplitude <= 0.20:
        raise ValueError("fold amplitude must be in [0, .20]")
    if fold_amplitude and (sides < 4 * fold_lobes or steps * (len(s) - 1) < 4 * fold_cycles):
        raise ValueError("fold sampling too coarse")
    rings = (len(s) - 1) * steps + 1
    if rings * sides + 2 > 500_000:
        raise ValueError("vertex budget exceeded")
    t = np.arange(steps, dtype=np.float64) / steps
    smooth = t * t * (3.0 - 2.0 * t)
    profile = []
    for a, b in zip(s[:-1], s[1:]):
        q = a + (b - a) * smooth[:, None]
        q[:, 0] = a[0] + (b[0] - a[0]) * t
        profile.append(q)
    p = np.concatenate([*profile, s[-1:]], axis=0)
    theta = np.arange(sides, dtype=np.float64) * (2 * np.pi / sides)
    ct, st = np.cos(theta), np.sin(theta)
    power = p[:, 5, None]
    norm = (np.abs(ct) ** power + np.abs(st) ** power) ** (1.0 / power)
    phase = (p[:, 0] - p[0, 0]) / (p[-1, 0] - p[0, 0])
    detail = 1 + fold_amplitude * np.sin(np.pi * phase[:, None]) ** 2 * np.sin(
        2 * np.pi * fold_cycles * phase[:, None] + fold_lobes * theta
    )
    xyz = np.stack((
        p[:, 1, None] + p[:, 3, None] * ct / norm * detail,
        np.broadcast_to(p[:, 0, None], (rings, sides)),
        p[:, 2, None] + p[:, 4, None] * st / norm * detail,
    ), axis=-1).reshape(-1, 3)
    # CCW seen from -Y at bottom; side winding points outwards.
    a = np.arange((rings - 1) * sides, dtype=np.int32).reshape(-1, sides)
    b = np.roll(a, -1, axis=1)
    c, d = b + sides, a + sides
    side = np.stack((a, d, c, a, c, b), axis=-1).reshape(-1, 3)
    first = np.arange(sides, dtype=np.int32)
    last = first + (rings - 1) * sides
    bottom = np.column_stack((np.full(sides, rings * sides), first, np.roll(first, -1)))
    top = np.column_stack((np.full(sides, rings * sides + 1), np.roll(last, -1), last))
    caps = p[[0, -1]][:, [1, 0, 2]]
    return Mesh(np.vstack((xyz, caps)), np.vstack((side, bottom, top)).astype(np.int32))


def mirror(mesh, *, axis=0, plane=0.0):
    """Return independent reflected vertices and reversed winding."""
    if type(axis) is not int or axis not in (0, 1, 2) or not np.isfinite(plane):
        raise ValueError("invalid mirror plane")
    v = mesh.vertices.copy()
    v[:, axis] = 2 * plane - v[:, axis]
    return Mesh(v, mesh.faces[:, [0, 2, 1]].copy())


def mesh_report(mesh):
    """Diagnostic for indexed mesh closure, orientation and degenerate faces.

    Closure of indexed edges is not proof of absence of self-intersection.
    """
    v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    if (v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.isfinite(v).all()
            or f.ndim != 2 or f.shape[1] != 3 or not len(f)
            or f.dtype.kind not in "iu" or f.min() < 0 or f.max() >= len(v)):
        raise ValueError("invalid indexed mesh")
    tri = v[f]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    edges = np.concatenate((f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]))
    undirected = np.sort(edges, axis=1)
    _, inv, counts = np.unique(undirected, axis=0, return_inverse=True, return_counts=True)
    balance = np.bincount(inv, weights=np.where(edges[:, 0] < edges[:, 1], 1, -1))
    # Shift origin to reduce cancellation for models far from zero.
    tri = tri - v[0]
    volume = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6
    return {
        "vertices": len(v), "triangles": len(f),
        "boundary_edges": int(np.count_nonzero(counts == 1)),
        "nonmanifold_edges": int(np.count_nonzero(counts > 2)),
        "orientation_errors": int(np.count_nonzero((counts == 2) & (balance != 0))),
        "degenerate_faces": int(np.count_nonzero(np.linalg.norm(cross, axis=1) <= 1e-15)),
        "signed_volume": float(volume),
        "bounds": [v.min(axis=0).tolist(), v.max(axis=0).tolist()],
    }
