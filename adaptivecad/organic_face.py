"""Parametric facial surface experiment, Y up, +Z forward, metres.

A single closed head loft with localized radial features and separate paired
eye/ear geometry. This is not a scan-derived face, a facial rig or a Boolean
union. Stable connectivity permits same-LOD morph targets.
"""

from dataclasses import dataclass, fields

import numpy as np

from adaptivecad.organic_mesh import Mesh, mirror, profile_loft


@dataclass(frozen=True)
class FaceParameters:
    jaw: float = 0.0
    cheek: float = 0.0
    nose: float = 0.0
    lips: float = 0.0
    brow: float = 0.0
    smile: float = 0.0
    ears: float = 0.0


@dataclass(frozen=True)
class Face:
    parts: dict[str, Mesh]
    landmarks: dict[str, tuple[float, float, float]]


def _bump(t, width):
    q = np.clip(1.0 - (t / width) ** 2, 0.0, 1.0)
    return q ** 3


def _ellipse(center, radii, sides, steps):
    """Closed ellipsoid approximation using profile stations, no pole weld."""
    x, y, z = center
    rx, ry, rz = radii
    rows = []
    for t in (-1., -.85, -.5, 0., .5, .85, 1.):
        r = max(.02, np.sqrt(max(0., 1 - t*t)))
        rows.append([y + ry*t, x, z, rx*r, rz*r, 2.])
    return profile_loft(rows, sides=sides, steps=steps)


def make_face(params=FaceParameters(), *, sides=128, steps=16):
    """Create a parameterized adult head around local chin Y=0.

    All controls are dimensionless [-1, 1]. Jaw changes the lower profile
    width. Cheek, nose, lips and brow change bounded radial feature relief;
    smile changes the curvature of a closed mouth groove, not jaw opening.
    Eyes and ears remain independently editable closed components.
    """
    if not isinstance(params, FaceParameters):
        raise ValueError("FaceParameters required")
    for field in fields(params):
        value = getattr(params, field.name)
        if not isinstance(value, (float, int)) or not np.isfinite(value) or abs(value) > 1:
            raise ValueError("face controls must be finite in [-1, 1]")
    if type(sides) is not int or sides < 32 or sides % 4 or sides > 256:
        raise ValueError("sides must be a multiple of 4 in [32, 256]")
    if type(steps) is not int or not 4 <= steps <= 32:
        raise ValueError("steps must be in [4, 32]")
    # 25 cm head, chin origin; nominal crown at Y=0.25.
    rows = [
        [0.000, 0., .017, .016, .020, 2.],
        [.020, 0., .012, .052, .065, 2.2],
        [.050, 0., .003, .069, .081, 2.3],
        [.085, 0., 0., .078, .095, 2.2],
        [.120, 0., -.003, .087, .098, 2.1],
        [.150, 0., -.003, .086, .097, 2.1],
        [.180, 0., -.008, .082, .092, 2.],
        [.218, 0., -.012, .065, .074, 2.],
        [.240, 0., -.012, .034, .039, 2.],
        [.250, 0., -.012, .004, .005, 2.],
    ]
    rows = np.asarray(rows, dtype=np.float64)
    rows[:, 3] *= 1 + .16 * params.jaw * _bump(rows[:, 0] - .041, .068)
    mesh = profile_loft(rows, sides=sides, steps=steps)
    v = mesh.vertices.copy()
    rings = (len(rows)-1)*steps+1
    ring = v[:rings*sides].reshape(rings, sides, 3)
    center = (ring + np.roll(ring, sides//2, axis=1))/2
    relative = ring - center
    theta = np.arctan2(relative[:, :, 0], relative[:, :, 2])
    y = ring[:, :, 1]

    def feature(a, h, wa, wy):
        return _bump(theta - a, wa) * _bump(y - h, wy)

    def pair(a, h, wa, wy):
        return feature(a, h, wa, wy) + feature(-a, h, wa, wy)

    # Compact support leaves the back and cap rims unchanged. Positive
    # radial scaling preserves each ring's angular order. It is not a
    # general intersection certificate for arbitrary surface tessellation.
    relief = (
        (.036 + .013*params.nose)*feature(0, .102, .28, .048)
        + (.018 + .008*params.nose)*feature(0, .136, .22, .044)
        + (.013 + .005*params.nose)*pair(.16, .091, .19, .021)
        + (.012 + .008*params.cheek)*pair(.65, .102, .45, .048)
        - .017*pair(.42, .141, .33, .025)
        + (.009 + .005*params.brow)*pair(.43, .167, .40, .021)
        + .008*feature(0, .025, .43, .024)
    )
    mouth_y = .061 + .007*params.smile*np.minimum((theta/.55)**2, 1)
    mouth = _bump(theta, .58)
    lip = .006 + .003*params.lips
    relief += mouth * (lip*_bump(y-mouth_y-.006, .012)
                       + lip*_bump(y-mouth_y+.006, .013)
                       - .0035*_bump(y-mouth_y, .0045))
    # Keep cap rings exactly intact even for feature overlap.
    relief *= np.minimum(1., np.minimum(y/.012, (.25-y)/.012)).clip(0., 1.)
    radial = np.linalg.norm(relative[:, :, [0, 2]], axis=2)
    factor = 1 + relief/radial
    if np.any(factor <= .5) or not np.isfinite(factor).all():
        raise ValueError("unsafe radial scaling")
    ring[:, :, 0] = center[:, :, 0] + relative[:, :, 0]*factor
    ring[:, :, 2] = center[:, :, 2] + relative[:, :, 2]*factor
    # Restore exact original cap rings (avoid roundoff on unchanged vertices).
    ring[0] = mesh.vertices[:sides]
    ring[-1] = mesh.vertices[(rings-1)*sides:rings*sides]

    small_sides = max(16, sides//4)
    small_steps = max(2, steps//4)
    eye = _ellipse((.035, .141, .076), (.012, .012, .012), small_sides, small_steps)
    ear = _ellipse((.087, .124, -.006), (.016*(1+.22*params.ears), .030,
                    .014), small_sides, small_steps)
    parts = {"head": Mesh(v, mesh.faces.copy()), "eye_r": eye, "eye_l": mirror(eye),
             "ear_r": ear, "ear_l": mirror(ear)}
    landmarks = {
        "chin": (0., 0., .017), "crown": (0., .25, -.012),
        "eye_r": (.035, .141, .076), "eye_l": (-.035, .141, .076),
        "ear_r": (.087, .124, -.006), "ear_l": (-.087, .124, -.006),
        "mouth_center": (0., .061, .08),
    }
    return Face(parts, landmarks)


def morph_delta(base, target):
    """Return independent vertex offsets for meshes with identical topology."""
    if (base.vertices.shape != target.vertices.shape
            or not np.array_equal(base.faces, target.faces)
            or not np.isfinite(base.vertices).all()
            or not np.isfinite(target.vertices).all()):
        raise ValueError("morph requires matching finite topology")
    return target.vertices - base.vertices
