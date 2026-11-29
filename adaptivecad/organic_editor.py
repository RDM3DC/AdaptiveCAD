"""Standalone character editor backend for the experimental organic tools.

The CPU preview is an orthographic, depth-sorted triangle approximation.
It is not the analytic viewport or a physically based renderer.
"""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from adaptivecad.organic_character import CharacterRecipe, build_character, pose_character
from adaptivecad.organic_equipment import EquipmentRecipe, equip_character, validate_equipment
from adaptivecad.organic_face import FaceParameters
from adaptivecad.organic_material import MaterialRecipe, generate_material
from adaptivecad.organic_skinning import axis_angle

JOINTS = ("head", "shoulder_r", "shoulder_l", "elbow_r", "elbow_l",
          "hip_r", "hip_l", "knee_r", "knee_l", "ankle_r", "ankle_l")
SURFACES = ("camouflage", "fabric", "painted_metal")


@dataclass(frozen=True)
class EditorState:
    recipe: CharacterRecipe = CharacterRecipe()
    lod: str = "far"
    surface: str = "camouflage"
    wear: float = .25
    angles: dict[str, float] = field(default_factory=dict)
    equipment: EquipmentRecipe | None = None


def validate(state):
    if state.equipment is not None:
        validate_equipment(state.equipment)
    r = state.recipe
    if (not isinstance(r, CharacterRecipe) or not isinstance(r.face, FaceParameters)
            or not np.isfinite(r.height) or not 1.2 <= r.height <= 2.3
            or not np.isfinite(r.build) or not .75 <= r.build <= 1.35
            or type(r.seed) is not int or not 0 <= r.seed < 2**32
            or state.lod not in ("far", "mid", "near") or state.surface not in SURFACES
            or not np.isfinite(state.wear) or not 0 <= state.wear <= 1
            or not isinstance(state.angles, dict) or set(state.angles)-set(JOINTS)):
        raise ValueError("invalid editor state")
    for value in asdict(r.face).values():
        if type(value) not in (float, int) or not np.isfinite(value) or abs(value)>1:
            raise ValueError("invalid face parameter")
    for angle in state.angles.values():
        if type(angle) not in (float, int) or not np.isfinite(angle) or abs(angle)>120:
            raise ValueError("invalid pose angle")


def encode_state(state):
    validate(state)
    payload=asdict(state)
    version=2 if state.equipment is not None else 1
    if version==1:
        payload.pop("equipment")
    return json.dumps({"version":version, **payload}, sort_keys=True, indent=2,
                      allow_nan=False)+"\n"


def decode_state(data):
    """Strict versioned recipe reader; no external file references or code."""
    if len(data)>16384:
        raise ValueError("recipe exceeds size limit")
    try:
        d=json.loads(data)
        base={"version","recipe","lod","surface","wear","angles"}
        if not isinstance(d,dict) or type(d.get("version")) is not int:
            raise ValueError("unknown recipe schema")
        equipment=None
        if d["version"]==2 and set(d)==base|{"equipment"}:
            e=dict(d["equipment"])
            if set(e)!=set(asdict(EquipmentRecipe())):
                raise ValueError("unknown equipment schema")
            for k in e:
                if k.endswith("_offset"):
                    e[k]=tuple(e[k])
            equipment=EquipmentRecipe(**e)
        elif d["version"]!=1 or set(d)!=base:
            raise ValueError("unknown recipe schema")
        r=dict(d["recipe"])
        if set(r)!={"height","build","face","seed"} or set(r["face"])!=set(asdict(FaceParameters())):
            raise ValueError("unknown character schema")
        r["face"]=FaceParameters(**r["face"])
        state=EditorState(CharacterRecipe(**r),d["lod"],d["surface"],d["wear"],d["angles"],equipment)
        validate(state)
        return state
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError("invalid recipe") from exc


class Editor:
    """Cache one rest asset and its shared material maps; poses are independent."""

    def __init__(self):
        self._key=None
        self._character=None
        self._material_key=None
        self._maps=None

    def evaluate(self,state):
        validate(state)
        key=(state.recipe,state.lod,state.equipment)
        if key!=self._key:
            self._character=build_character(state.recipe,lod=state.lod)
            if state.equipment is not None:
                self._character=equip_character(self._character,state.recipe,state.equipment,lod=state.lod)
            self._key=key
        mkey=(state.recipe.seed,state.wear,state.surface)
        if mkey!=self._material_key:
            self._maps={name:generate_material(MaterialRecipe(kind=kind,seed=state.recipe.seed,
                                                              size=128,wear=state.wear))
                        for name,kind in (("skin","skin"),("camouflage",state.surface),
                                          ("boot","fabric"),("gear","painted_metal"))}
            self._material_key=mkey
        rotations={k:axis_angle([0,1,0] if k=="head" else [1,0,0],np.deg2rad(v))
                   for k,v in state.angles.items()}
        return self._character,pose_character(self._character,rotations),self._maps


def preview(character,positions,maps,*,yaw=0.,pitch=0.,size=(480,640),head_only=False):
    """Render a deterministic inspection image with flat directional lighting.

    Painter order can be incorrect for intersecting triangles; texture color
    is sampled at each triangle centroid, no perspective or normal mapping.
    """
    if (not np.isfinite([yaw,pitch]).all() or len(size)!=2
            or any(type(x) is not int or not 64<=x<=2048 for x in size)):
        raise ValueError("invalid preview camera")
    cy,sy=np.cos(np.deg2rad(yaw)),np.sin(np.deg2rad(yaw))
    cx,sx=np.cos(np.deg2rad(pitch)),np.sin(np.deg2rad(pitch))
    ry=np.array([[cy,0,-sy],[0,1,0],[sy,0,cy]])
    rx=np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])
    rot=rx@ry
    selected=[name for name in character.parts if not head_only or
              name in ("head","eye_r","eye_l","ear_r","ear_l","gear_helmet","gear_helmet_rim",
                       "gear_earcup_r","gear_earcup_l")]
    triangles=[]
    colors=[]
    for name in selected:
        part=character.parts[name]
        f=part.mesh.faces
        tri=(positions[name]@rot.T)[f]
        triangles.append(tri)
        if part.material=="eye":
            color=np.broadcast_to([170,168,155],(len(f),3))
        else:
            tex=maps[part.material].base_color
            uv=part.mesh.uv[f].mean(axis=1)
            u=(uv[:,0]*tex.shape[1]).astype(int)%tex.shape[1]
            v=((1-uv[:,1])*tex.shape[0]).astype(int)%tex.shape[0]
            color=tex[v,u]
        colors.append(color)
    tri=np.concatenate(triangles)
    color=np.concatenate(colors).astype(float)
    low=tri[:,:,:2].min(axis=(0,1))
    high=tri[:,:,:2].max(axis=(0,1))
    scale=.90*min(size[0]/max(high[0]-low[0],1e-9),size[1]/max(high[1]-low[1],1e-9))
    xy=(tri[:,:,:2]-(low+high)/2)*scale
    xy[:,:,0]+=size[0]/2
    xy[:,:,1]=size[1]/2-xy[:,:,1]
    norm=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    norm/=np.maximum(np.linalg.norm(norm,axis=1,keepdims=True),1e-15)
    light=np.array([-.35,.55,.76])
    light/=np.linalg.norm(light)
    shade=.35+.65*np.maximum(norm@light,0)
    rgb=np.rint(color*shade[:,None]).clip(0,255).astype(np.uint8)
    image=Image.new("RGB",size,(27,33,42))
    draw=ImageDraw.Draw(image)
    for i in np.argsort(tri[:,:,2].mean(axis=1),kind="stable"):
        if norm[i,2]>0:
            draw.polygon([tuple(p) for p in xy[i]],fill=tuple(rgb[i]))
    return image


def export_character(directory,state,editor):
    """Export one selected posed LOD, diffuse OBJ/MTL and exact recipe.

    A new directory is required. This is not an animated/skinned GLB export.
    """
    character,positions,maps=editor.evaluate(state)
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=False)
    (directory/"recipe.json").write_text(encode_state(state),encoding="utf-8")
    lines=[]
    for name,material in maps.items():
        Image.fromarray(material.base_color).save(directory/(name+".png"))
        lines.append(f"newmtl {name}\nKd 1 1 1\nmap_Kd {name}.png\n")
    lines.append("newmtl eye\nKd .65 .65 .60\n")
    (directory/"character.mtl").write_text("\n".join(lines),encoding="ascii")
    with (directory/"character.obj").open("x",encoding="ascii") as out:
        out.write("mtllib character.mtl\n")
        offset=1
        for name,part in character.parts.items():
            out.write(f"o {name}\nusemtl {part.material}\n")
            for v in positions[name]:
                out.write("v "+" ".join(format(x,".17g") for x in v)+"\n")
            for uv in part.mesh.uv:
                out.write("vt "+" ".join(format(x,".17g") for x in uv)+"\n")
            for tri in part.mesh.faces:
                out.write("f "+" ".join(f"{int(x)+offset}/{int(x)+offset}" for x in tri)+"\n")
            offset+=len(part.mesh.vertices)
