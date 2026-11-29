"""Two-bone IK and contact-target gait experiment.

World-space ankle targets, metres, Y up, +Z forward. Pelvis rest orientation
is assumed; root translation is supported. No terrain collision or dynamics.
"""
from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_skinning import _conj, _mul, _rotate, pose_transforms


def _vector(value):
    v = np.asarray(value, dtype=float)
    if v.shape != (3,) or not np.isfinite(v).all():
        raise ValueError("expected finite 3-vector")
    return v


def _unit(v):
    length = np.linalg.norm(v)
    if length < 1e-10:
        raise ValueError("degenerate direction")
    return v / length


def _shortest_arc(a, b):
    a, b = _unit(a), _unit(b)
    dot = np.clip(np.dot(a, b), -1., 1.)
    if dot < -1 + 1e-12:
        axis = _unit(np.cross(a, np.eye(3)[np.argmin(np.abs(a))]))
        return np.r_[0., axis]
    q = np.r_[1 + dot, np.cross(a, b)]
    return q / np.linalg.norm(q)


@dataclass(frozen=True)
class LimbSolution:
    rotations: dict[str, np.ndarray]
    knee: np.ndarray
    ankle: np.ndarray


def solve_leg(rig, side, ankle, *, root_translation=(0., 0., 0.), pole=(0., 0., 1.)):
    """Solve one two-bone leg with a world-space ankle and bend direction.

    Explicitly reject unreachable or singular targets rather than silently
    clamping. Ankle counter-rotation preserves the rest foot orientation.
    Assumes pelvis has no local rotation and the rest axes align with world.
    """
    if side not in ("r", "l"):
        raise ValueError("unknown leg")
    target, root, pole = _vector(ankle), _vector(root_translation), _vector(pole)
    names = tuple(k + "_" + side for k in ("hip", "knee", "ankle"))
    i, j, k = [rig.names.index(name) for name in names]
    if rig.parents[j] != i or rig.parents[k] != j or rig.parents[i] != 0:
        raise ValueError("expected direct pelvis/hip/knee/ankle chain")
    h, mid, end = rig.pivots[[i, j, k]]
    upper, lower = mid-h, end-mid
    a, b = np.linalg.norm(upper), np.linalg.norm(lower)
    hip = h + root
    direction = target - hip
    distance = np.linalg.norm(direction)
    if not abs(a-b)+1e-8 < distance < a+b-1e-8:
        raise ValueError("unreachable or singular ankle target")
    axis = _unit(direction)
    bend = _unit(pole - np.dot(pole, axis)*axis)
    along = (a*a + distance*distance - b*b)/(2*distance)
    knee = hip + along*axis + np.sqrt(max(0., a*a-along*along))*bend
    hip_q = _shortest_arc(upper, knee-hip)
    knee_world = _shortest_arc(lower, target-knee)
    knee_local = _mul(_conj(hip_q), knee_world)
    ankle_local = _conj(knee_world)
    return LimbSolution(dict(zip(names, (hip_q, knee_local, ankle_local))), knee, target.copy())


@dataclass(frozen=True)
class GaitSample:
    rotations: dict[str, np.ndarray]
    root_translation: np.ndarray
    targets: dict[str, np.ndarray]
    stance: dict[str, bool]


def grounded_gait(rig, phase, *, kind="walk", ground=(0., 0.)):
    """Evaluate a forward-moving gait across arbitrary nonnegative cycles.

    Each stance ankle target is fixed in world space until toe-off. Swing
    uses a smoothstep horizontal trajectory and a squared-sine lift. Ground
    inputs are per-foot height offsets (right,left) relative to rest floor,
    constant during this evaluation; not a terrain sampler. Rest floor is
    assumed at Y=0 for the original foot meshes. No balance or contact force.
    """
    if kind not in ("walk", "run") or not np.isfinite(phase) or not 0 <= phase <= 10000:
        raise ValueError("invalid gait phase or kind")
    ground = np.asarray(ground, dtype=float)
    if ground.shape != (2,) or not np.isfinite(ground).all() or np.any(abs(ground)>.12):
        raise ValueError("invalid ground offsets")
    hip = rig.pivots[rig.names.index("hip_r")]
    ankle = rig.pivots[rig.names.index("ankle_r")]
    scale = (hip[1]-ankle[1])/.79
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("invalid rest leg")
    stride, duty, lift, drop = ((.32,.60,.075,.075) if kind=="walk"
                                else (.48,.45,.12,.115))
    stride, lift, drop = stride*scale, lift*scale, drop*scale
    root = np.array([0., float(ground.min())-drop, stride*phase])
    rotations, targets, stance = {}, {}, {}
    for side,offset,height in zip(("r","l"),(0.,.5),ground):
        p = phase+offset
        cycle = np.floor(p)
        local = p-cycle
        rest = rig.pivots[rig.names.index("ankle_"+side)]
        z = stride*(cycle-offset+duty/2)
        y = float(height)
        in_stance = local < duty
        if not in_stance:
            u = (local-duty)/(1-duty)
            z += stride*u*u*(3-2*u)
            y += lift*np.sin(np.pi*u)**2
        target = rest + [0.,y,z]
        solution = solve_leg(rig,side,target,root_translation=root)
        rotations.update(solution.rotations)
        targets[side] = target
        stance[side] = in_stance
    return GaitSample(rotations,root,targets,stance)


def ankle_errors(rig, sample):
    """Forward-kinematics diagnostic against target ankle positions."""
    q,t = pose_transforms(rig,sample.rotations,sample.root_translation)
    result = {}
    for side,target in sample.targets.items():
        i = rig.names.index("ankle_"+side)
        actual = _rotate(q[i],rig.pivots[i])+t[i]
        result[side] = float(np.linalg.norm(actual-target))
    return result
