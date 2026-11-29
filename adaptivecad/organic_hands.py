"""Editable five-digit hands with a dedicated articulated finger hierarchy.

Rest axes match the existing mannequin. Fingers use simple longitudinal
lofts and blended hinge weights; palms and fingers are overlapping shells.
Not an anatomically validated or collision-safe hand.
"""
import numpy as np

from adaptivecad.organic_character import Character, CharacterPart
from adaptivecad.organic_mesh import profile_loft
from adaptivecad.organic_sampling import TexturedMesh, loft_uv
from adaptivecad.organic_skinning import Skeleton, axis_angle

DIGITS = ("thumb", "index", "middle", "ring", "little")


def _digit_spec(digit):
    # X centre, root Y, length, radius X/Z and sideways tip spread.
    return {
        "thumb": (-.031,-.022,.068,.012,.012,-.025),
        "index": (-.026,-.069,.084,.009,.010,-.003),
        "middle": (-.008,-.072,.092,.0095,.0105,0.),
        "ring": (.011,-.071,.085,.0085,.0095,.003),
        "little": (.027,-.065,.069,.0075,.008,.008),
    }[digit]


def _name(side,digit,index):
    return f"finger_{side}_{digit}_{index}"


def detail_hands(character, body_recipe, *, lod="mid", gloves=True):
    """Replace the two simple hands with palms and continuous finger lofts.

    Preserve existing joint ordering, extend each wrist with five 3-joint
    chains, and expand existing weights with zeros. Existing meshes remain
    shared; the old skeleton and weight arrays are not mutated.
    """
    if lod not in ("far","mid","near") or type(gloves) is not bool:
        raise ValueError("invalid hand options")
    rig = character.skeleton
    if len(rig.names)!=16 or any(_name("r",d,0) in rig.names for d in DIGITS):
        raise ValueError("expected the unextended 16-joint mannequin skeleton")
    if any(k not in character.parts for k in ("hand_r","hand_l")):
        raise ValueError("missing mannequin hands")
    scale = body_recipe.height/1.78
    factor = np.array([scale*body_recipe.build,scale,scale*body_recipe.build])
    if not np.isfinite(factor).all() or np.any(factor<=0):
        raise ValueError("invalid body proportions")
    sides,steps = {"far":(12,3),"mid":(24,6),"near":(32,8)}[lod]
    names = list(rig.names)
    parents = list(rig.parents)
    pivots = [p.copy() for p in rig.pivots]
    bindings = {}
    for side,sign in (("r",1),("l",-1)):
        wrist = rig.names.index("wrist_"+side)
        origin = rig.pivots[wrist]
        for digit in DIGITS:
            x,y,length,_,_,spread = _digit_spec(digit)
            chain = []
            for k,depth in enumerate((0.,.45,.75)):
                chain.append(len(names))
                names.append(_name(side,digit,k))
                parents.append(wrist if k==0 else chain[k-1])
                point = np.array([(x+spread*depth)*sign,y-length*depth,.012 if digit=="thumb" else 0.])
                pivots.append(origin+point*factor)
            bindings[(side,digit)] = chain
    skeleton = Skeleton(tuple(names),tuple(parents),np.asarray(pivots))
    n = len(names)
    parts = {name: CharacterPart(part.mesh,np.pad(part.weights,((0,0),(0,n-len(rig.names)))),
                                 part.material)
             for name,part in character.parts.items() if name not in ("hand_r","hand_l")}
    material = "boot" if gloves else "skin"

    def put(side,name,rows,weights_fn):
        wrist = rig.names.index("wrist_"+side)
        local = np.asarray(rows,dtype=float).copy()
        # Loft is sampled in local, unscaled Y; weights use the same coordinate.
        canonical = loft_uv(profile_loft(local,sides=sides,steps=steps),sides)
        sign = 1 if side=="r" else -1
        v = canonical.vertices*factor*np.array([sign,1,1])+rig.pivots[wrist]
        f = canonical.faces.copy()
        if sign<0:
            f = f[:,[0,2,1]]
        mesh = TexturedMesh(v,f,canonical.uv.copy(),canonical.source_indices.copy())
        weights = weights_fn(canonical.vertices)
        if name in parts:
            raise ValueError("hand part name collision")
        parts[name] = CharacterPart(mesh,weights,material)

    for side in ("r","l"):
        wrist = rig.names.index("wrist_"+side)
        def palm_weights(v):
            w = np.zeros((len(v),n))
            w[:,wrist] = 1
            return w

        put(side,"hand_"+side,[
            [-.077,0,0,.036,.018,2.5],
            [-.060,0,0,.043,.023,2.7],
            [-.028,0,0,.038,.024,2.4],
            [.006,0,0,.031,.023,2.1]],palm_weights)

        for digit in DIGITS:
            x,y,length,rx,rz,spread = _digit_spec(digit)
            chain = bindings[(side,digit)]
            rows = []
            for depth,radius in ((1.,.28),(.94,.7),(.76,.83),(.47,.95),(.12,1.),(-.09,.84)):
                rows.append([y-depth*length,x+spread*depth,.012 if digit=="thumb" else 0.,
                             rx*radius,rz*radius,2.2])

            def finger_weights(v):
                depth = (y-v[:,1])/length
                a = np.clip((depth-.37)/.16,0,1)
                b = np.clip((depth-.67)/.16,0,1)
                a,b = a*a*(3-2*a),b*b*(3-2*b)
                w = np.zeros((len(v),n))
                w[:,chain[0]],w[:,chain[1]],w[:,chain[2]] = 1-a,a-b,b
                return w

            put(side,f"hand_{side}_{digit}",rows,finger_weights)
    return Character(parts,skeleton)


def finger_curl(side, digit, amount):
    """Return three local flexion quaternions for one digit.

    A dimensionless 0..1 curl bends around the shared X axis. The thumb
    is a simplified flexion chain, not a full opposition model.
    """
    if side not in ("r","l") or digit not in DIGITS or not np.isfinite(amount) or not 0<=amount<=1:
        raise ValueError("invalid finger curl")
    return {_name(side,digit,k): axis_angle([1,0,0],-amount*np.deg2rad(angle))
            for k,angle in enumerate((55.,85.,55.))}
