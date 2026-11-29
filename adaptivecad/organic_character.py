"""Unified organic character authoring pilot: body, face, rig and UVs.

This combines the experimental APIs without changing their geometry contracts.
It is a stylized mannequin with assigned materials, not a finished soldier.
"""
from dataclasses import dataclass

import numpy as np

from adaptivecad.organic_anatomy import mannequin
from adaptivecad.organic_face import FaceParameters, make_face
from adaptivecad.organic_mesh import Mesh
from adaptivecad.organic_sampling import TexturedMesh, loft_uv
from adaptivecad.organic_skinning import (
    mannequin_skeleton,
    part_weights,
    pose_transforms,
    skin,
)


@dataclass(frozen=True)
class CharacterRecipe:
    height: float = 1.78
    build: float = 1.
    face: FaceParameters = FaceParameters()
    seed: int = 42


@dataclass(frozen=True)
class CharacterPart:
    mesh: TexturedMesh
    weights: np.ndarray
    material: str


@dataclass(frozen=True)
class Character:
    parts: dict[str, CharacterPart]
    skeleton: object


LODS = {"near": (64,16,128,16), "mid": (32,8,64,8), "far": (16,4,32,4)}


def build_character(recipe=CharacterRecipe(), *, lod="mid"):
    """Build rest geometry with stable part names and seam-safe skin weights.

    Adaptive sampling is a separate authoring option; the character uses
    fixed ring layouts to preserve stable per-LOD morph correspondence.
    """
    if not isinstance(recipe,CharacterRecipe) or lod not in LODS:
        raise ValueError("invalid character recipe or LOD")
    if type(recipe.seed) is not int or not 0<=recipe.seed<2**32:
        raise ValueError("invalid material seed")
    sides,steps,fs,ft=LODS[lod]
    body=mannequin(height=recipe.height,build=recipe.build,sides=sides,steps=steps)
    rig=mannequin_skeleton(body)
    face=make_face(recipe.face,sides=fs,steps=ft)
    scale=recipe.height/1.78
    meshes={k:(v,sides,k) for k,v in body.parts.items() if k!="head"}
    for name,m in face.parts.items():
        v=m.vertices*np.array([scale*recipe.build,scale,scale*recipe.build])
        v[:,1]+=1.53*scale
        meshes[name]=(Mesh(v,m.faces.copy()),fs if name=="head" else max(16,fs//4),"head")

    parts={}
    for name,(m,n,binding) in meshes.items():
        if name.endswith("_l"):
            right=meshes[name[:-1]+"r"][0]
            canonical=loft_uv(right,n)
            textured=TexturedMesh(m.vertices[canonical.source_indices].copy(),
                                  canonical.faces[:,[0,2,1]].copy(),
                                  canonical.uv.copy(),canonical.source_indices.copy())
        else:
            textured=loft_uv(m,n)
        w=part_weights(rig,binding,m.vertices)[textured.source_indices].copy()
        material=("skin" if name in ("head","neck","ear_r","ear_l","hand_r","hand_l")
                  else "eye" if name.startswith("eye_")
                  else "boot" if name.startswith("foot_") else "camouflage")
        parts[name]=CharacterPart(textured,w,material)
    return Character(parts,rig)


def pose_character(character, rotations=None, *, root_translation=(0.,0.,0.)):
    """Independent posed vertex arrays; UVs, weights and rest geometry unchanged."""
    transform=pose_transforms(character.skeleton,rotations,root_translation)
    return {name:skin(part.mesh.vertices,part.weights,transform)
            for name,part in character.parts.items()}
