"""Parametric protective equipment and named rigid attachment sockets.

Visual props only, not certified protective designs. Metres, Y up, +Z forward.
Equipment overlaps the mannequin by design; no collision or physical fit solver.
"""
from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_character import Character, CharacterPart
from adaptivecad.organic_mesh import profile_loft
from adaptivecad.organic_sampling import loft_uv

GROUPS = ("helmet", "vest", "pack", "belt")


@dataclass(frozen=True)
class EquipmentRecipe:
    helmet: bool = True
    vest: bool = True
    pack: bool = True
    belt: bool = True
    helmet_offset: tuple[float, float, float] = (0., 0., 0.)
    vest_offset: tuple[float, float, float] = (0., 0., 0.)
    pack_offset: tuple[float, float, float] = (0., 0., 0.)
    belt_offset: tuple[float, float, float] = (0., 0., 0.)
    pouch_count: int = 3


def validate_equipment(recipe):
    if not isinstance(recipe, EquipmentRecipe):
        raise ValueError("invalid equipment recipe")
    if type(recipe.pouch_count) is not int or not 0 <= recipe.pouch_count <= 4:
        raise ValueError("pouch_count must be 0..4")
    for name in GROUPS:
        if type(getattr(recipe,name)) is not bool:
            raise ValueError("equipment switches must be boolean")
        offset = np.asarray(getattr(recipe,name+"_offset"),dtype=float)
        if offset.shape!=(3,) or not np.isfinite(offset).all() or np.any(abs(offset)>.08):
            raise ValueError("socket offsets must be within +/- 0.08 metres")


def socket_positions(character,recipe):
    """Rest-space anchor positions with user-authored offsets.

    The anchors are bone pivots; local rest axes align with world axes.
    Offsets are absolute metres, independent of body proportions.
    """
    validate_equipment(recipe)
    joints = {"helmet":"head","vest":"chest","pack":"chest","belt":"pelvis"}
    rig=character.skeleton
    return {name:rig.pivots[rig.names.index(joint)].copy()
            +np.asarray(getattr(recipe,name+"_offset"),dtype=float)
            for name,joint in joints.items() if getattr(recipe,name)}


def equip_character(character, body_recipe, equipment=EquipmentRecipe(), *, lod="mid"):
    """Return an independent parts mapping plus new rigid-bound props.

    Original character parts and skeleton are shared, not copied or mutated.
    Each generated part uses the canonical loft layout with seam-safe UVs.
    """
    validate_equipment(equipment)
    if lod not in ("far","mid","near"):
        raise ValueError("unknown equipment LOD")
    sides,steps={"far":(12,3),"mid":(24,5),"near":(48,8)}[lod]
    rig=character.skeleton
    parts=dict(character.parts)
    scale=body_recipe.height/1.78
    factors=np.array([scale,scale*body_recipe.build,scale*body_recipe.build,
                      scale*body_recipe.build,scale*body_recipe.build])
    bindings={"helmet":"head","vest":"chest","pack":"chest","belt":"pelvis"}

    def add(group,name,rows,material="gear"):
        if name in parts:
            raise ValueError("equipment part name collision")
        p=np.asarray(rows,dtype=float).copy()
        p[:,:5]*=factors
        dx,dy,dz=getattr(equipment,group+"_offset")
        p[:,:3]+=[dy,dx,dz]
        mesh=loft_uv(profile_loft(p,sides=sides,steps=steps),sides)
        weights=np.zeros((len(mesh.vertices),len(rig.names)))
        weights[:,rig.names.index(bindings[group])]=1.
        parts[name]=CharacterPart(mesh,weights,material)

    def box(group,name,x,y,z,rx,ry,rz,material="gear"):
        add(group,name,[[y-ry,x,z,rx*.86,rz*.86,4],
                        [y-ry*.72,x,z,rx,rz,4],
                        [y+ry*.72,x,z,rx,rz,4],
                        [y+ry,x,z,rx*.86,rz*.86,4]],material)

    if equipment.helmet:
        add("helmet","gear_helmet",[
            [1.692,0,-.006,.101,.111,2.3],
            [1.716,0,-.009,.107,.114,2.2],
            [1.76,0,-.012,.099,.106,2],
            [1.80,0,-.014,.065,.074,2],
            [1.815,0,-.014,.012,.015,2]])
        add("helmet","gear_helmet_rim",[
            [1.682,0,-.006,.105,.116,2.6],
            [1.693,0,-.006,.108,.118,2.6],
            [1.706,0,-.006,.105,.116,2.6]],"boot")
        for side,sign in (("r",1),("l",-1)):
            box("helmet","gear_earcup_"+side,sign*.104,1.655,-.005,.018,.039,.035,"boot")

    if equipment.vest:
        box("vest","gear_vest_front",0,1.245,.121,.157,.162,.041)
        box("vest","gear_vest_back",0,1.245,-.119,.155,.159,.037)
        for side,sign in (("r",1),("l",-1)):
            box("vest","gear_vest_side_"+side,sign*.153,1.195,0,.035,.11,.092,"boot")
            box("vest","gear_shoulder_strap_"+side,sign*.115,1.425,0,.039,.031,.104,"boot")
        for i in range(equipment.pouch_count):
            x=(i-(equipment.pouch_count-1)/2)*.073
            box("vest",f"gear_front_pouch_{i}",x,1.18,.184,.031,.074,.032,"camouflage")
            box("vest",f"gear_pouch_flap_{i}",x,1.239,.203,.033,.016,.017,"boot")

    if equipment.pack:
        box("pack","gear_pack_main",0,1.255,-.224,.151,.185,.082,"camouflage")
        box("pack","gear_pack_top",0,1.429,-.226,.14,.033,.078,"boot")
        box("pack","gear_pack_pocket",0,1.18,-.302,.11,.096,.027,"camouflage")
        for side,sign in (("r",1),("l",-1)):
            box("pack","gear_pack_side_"+side,sign*.162,1.21,-.224,.027,.103,.054,"boot")

    if equipment.belt:
        add("belt","gear_belt",[
            [.951,0,0,.166,.112,3],
            [.965,0,0,.174,.119,3],
            [.99,0,0,.168,.115,3]],"boot")
        box("belt","gear_buckle",0,.971,.121,.037,.020,.017)
        for side,sign in (("r",1),("l",-1)):
            box("belt","gear_utility_"+side,sign*.169,.92,.041,.031,.062,.045,"camouflage")
    return Character(parts,rig)
