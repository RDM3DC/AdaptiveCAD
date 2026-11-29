"""Parametric anatomy and garment authoring on the organic loft mesh API.

A stylized standing mannequin, not a medically accurate or fused human body.
All lengths are metres, Y up and +Z forward. The tools do not modify inputs.
"""

from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_mesh import Mesh, mesh_report, mirror, profile_loft


@dataclass(frozen=True)
class Body:
    parts: dict[str, Mesh]
    landmarks: dict[str, tuple[float, float, float]]


def mannequin(*, height=1.78, build=1.0, sides=48, steps=8):
    """Build individually editable closed parts and matching joint landmarks.

    Height and build scale are independent; build scales horizontal dimensions.
    Profiles overlap at anatomical joints. No surface welding or skinning.
    """
    if not np.isfinite(height) or not 1.2 <= height <= 2.3:
        raise ValueError("height must be in [1.2, 2.3] metres")
    if not np.isfinite(build) or not .75 <= build <= 1.35:
        raise ValueError("build must be in [.75, 1.35]")
    scale = height / 1.78
    # Reference adult proportions; each row is y, x, z, rx, rz, power.
    profiles = {
        "pelvis": [
            [.80, 0, 0, .13, .095, 2.4],
            [.91, 0, -.012, .175, .118, 2.5],
            [1.04, 0, 0, .145, .10, 2.2],
        ],
        "torso": [
            [.97, 0, 0, .145, .10, 2.2],
            [1.12, 0, -.005, .153, .105, 2.2],
            [1.29, 0, .003, .195, .123, 2.2],
            [1.43, 0, 0, .205, .109, 2.1],
            [1.50, 0, 0, .075, .065, 2.0],
        ],
        "neck": [
            [1.43, 0, 0, .068, .064, 2.0],
            [1.53, 0, -.005, .060, .058, 2.0],
            [1.59, 0, .003, .064, .060, 2.0],
        ],
        "head": [
            [1.53, 0, .010, .045, .055, 2.0],
            [1.59, 0, .024, .080, .091, 2.2],
            [1.67, 0, .001, .092, .104, 2.0],
            [1.73, 0, -.006, .075, .084, 2.0],
            [1.78, 0, -.008, .009, .010, 2.0],
        ],
        "leg_r": [
            [.11, .103, 0, .047, .054, 2.0],
            [.26, .105, -.012, .064, .067, 2.0],
            [.48, .115, .008, .065, .071, 2.0],
            [.69, .121, -.010, .092, .091, 2.1],
            [.93, .108, -.006, .099, .102, 2.0],
        ],
        "foot_r": [
            [0, .103, .055, .061, .122, 2.8],
            [.045, .103, .053, .065, .128, 2.6],
            [.10, .103, .014, .052, .075, 2.2],
            [.14, .103, 0, .045, .050, 2.0],
        ],
        "arm_r": [
            [.91, .268, .012, .036, .032, 2.0],
            [1.08, .265, .006, .054, .049, 2.0],
            [1.20, .253, 0, .047, .048, 2.0],
            [1.37, .233, 0, .067, .062, 2.0],
            [1.46, .206, 0, .060, .061, 2.0],
        ],
        "hand_r": [
            [.76, .268, .022, .018, .017, 2.2],
            [.82, .269, .016, .043, .028, 2.4],
            [.90, .268, .012, .041, .031, 2.2],
            [.94, .268, .012, .033, .029, 2.0],
        ],
    }
    parts = {}
    for name, rows in profiles.items():
        p = np.asarray(rows, dtype=np.float64)
        p[:, :5] *= np.array([scale, scale * build, scale * build,
                              scale * build, scale * build])
        parts[name] = profile_loft(p, sides=sides, steps=steps)
        if name.endswith("_r"):
            parts[name[:-1] + "l"] = mirror(parts[name])
    joints = {
        "pelvis": (0, .91, 0), "chest": (0, 1.32, 0),
        "neck": (0, 1.50, 0), "head": (0, 1.60, 0),
    }
    for side, sign in (("r", 1), ("l", -1)):
        for name, x, y, z in (
            ("hip", .108, .91, -.006), ("knee", .115, .48, .008),
            ("ankle", .103, .12, 0), ("shoulder", .206, 1.43, 0),
            ("elbow", .253, 1.20, 0), ("wrist", .268, .93, .012),
        ):
            joints[name + "_" + side] = (sign * x, y, z)
    landmarks = {k: (x * scale * build, y * scale, z * scale * build)
                 for k, (x, y, z) in joints.items()}
    return Body(parts, landmarks)


def sculpt(mesh, center, radius, displacement):
    """Compact-support displacement brush with smooth falloff.

    Displacement is a vector in world coordinates, not a normal offset.
    Only vertices strictly within radius are modified. Topology is unchanged;
    a user can still produce self-intersections or flipped triangles.
    """
    c = np.asarray(center, dtype=np.float64)
    d = np.asarray(displacement, dtype=np.float64)
    if (c.shape != (3,) or d.shape != (3,) or not np.isfinite(c).all()
            or not np.isfinite(d).all() or not np.isfinite(radius)
            or radius <= 0 or np.linalg.norm(d) > .25 * radius):
        raise ValueError("invalid brush or displacement exceeds quarter radius")
    mesh_report(mesh)
    v = np.asarray(mesh.vertices, dtype=np.float64).copy()
    q = np.linalg.norm(v - c, axis=1) / radius
    mask = q < 1
    w = (1 - q[mask] ** 2) ** 3
    v[mask] += w[:, None] * d
    return Mesh(v, mesh.faces.copy())


def fitted_layer(sections, *, radial_clearance=.008, sides=48, steps=8):
    """Return corresponding inner and outer profile lofts.

    The same sampled ring directions are used for both meshes. Outer vertices
    are displaced radially from their section centre by exactly clearance.
    Caps stay coplanar: this is a garment envelope, not a watertight offset
    shell or a guaranteed nearest-surface clearance. No folds are applied.
    """
    if not np.isfinite(radial_clearance) or not 0 < radial_clearance <= .10:
        raise ValueError("radial clearance must be in (0, .10] metres")
    inner = profile_loft(sections, sides=sides, steps=steps)
    rings = (len(sections) - 1) * steps + 1
    v = inner.vertices.copy()
    ring = v[:rings * sides].reshape(rings, sides, 3)
    # Even ring samples have centrally symmetric opposite vertices.
    if sides % 2:
        raise ValueError("fitting requires even side count")
    center = (ring + np.roll(ring, sides // 2, axis=1)) / 2
    direction = ring - center
    direction[:, :, 1] = 0
    direction /= np.linalg.norm(direction, axis=2, keepdims=True)
    ring += radial_clearance * direction
    return inner, Mesh(v, inner.faces.copy())
