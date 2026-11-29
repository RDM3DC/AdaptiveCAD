"""Authored in-place motion clips for the organic character rig.

Standard glTF uses linear blend skinning, not the experimental DQ preview.
These are illustrative periodic poses; no contact or IK guarantee.
"""
import numpy as np

from adaptivecad.organic_hands import DIGITS, finger_curl
from adaptivecad.organic_skinning import axis_angle

DURATIONS = {"walk": 1.2, "run": .8, "crouch": 2., "turn": 1.4}


def clip_pose(name, phase, rig):
    """Return local joint quaternions and root displacement in metres."""
    if name not in DURATIONS or not np.isfinite(phase) or not 0 <= phase <= 1:
        raise ValueError("invalid clip or phase")
    # Canonicalize the final key for exact loop continuity.
    phase = 0. if phase == 1 else phase
    a = 2*np.pi*phase
    wave = np.sin(a)
    rise = (1-np.cos(a))/2
    rotations = {}
    root = np.zeros(3)
    if name in ("walk","run"):
        run = name == "run"
        swing = .65 if run else .35
        for side, sign in (("r",1),("l",-1)):
            rotations["hip_"+side] = axis_angle([1,0,0],sign*swing*wave)
            rotations["knee_"+side] = axis_angle([1,0,0],(.95 if run else .55)*max(0.,sign*wave))
            rotations["shoulder_"+side] = axis_angle([1,0,0],-sign*swing*.7*wave)
            rotations["elbow_"+side] = axis_angle([1,0,0],-.7 if run else -.25)
        root[1] = (.035 if run else .015)*np.sin(a)**2
    elif name == "crouch":
        for side in ("r","l"):
            rotations["hip_"+side] = axis_angle([1,0,0],-.65*rise)
            rotations["knee_"+side] = axis_angle([1,0,0],1.3*rise)
            rotations["ankle_"+side] = axis_angle([1,0,0],-.65*rise)
            rotations["elbow_"+side] = axis_angle([1,0,0],-.4*rise)
        root[1] = -.18*rise
    else:
        rotations["pelvis"] = axis_angle([0,1,0],.65*wave)
        rotations["head"] = axis_angle([0,1,0],.25*wave)
        for side,sign in (("r",1),("l",-1)):
            rotations["knee_"+side] = axis_angle([1,0,0],.3*max(0.,sign*wave))
    if "finger_r_index_0" in rig.names:
        for side in ("r","l"):
            for digit in DIGITS:
                rotations.update(finger_curl(side,digit,.35))
    return rotations,root
