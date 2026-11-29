"""Export an equipped mannequin with procedural seams and articulated hands."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from PIL import Image

from adaptivecad.organic_character import (
    Character,
    CharacterRecipe,
    build_character,
    pose_character,
)
from adaptivecad.organic_editor import Editor, EditorState, preview
from adaptivecad.organic_equipment import EquipmentRecipe, equip_character
from adaptivecad.organic_hands import DIGITS, detail_hands, finger_curl
from adaptivecad.organic_seams import add_garment_seams


def export_obj(path, character, points):
    with path.open("x",encoding="ascii") as f:
        f.write("mtllib materials.mtl\n")
        offset=1
        for name,part in character.parts.items():
            f.write(f"o {name}\nusemtl {part.material}\n")
            for v in points[name]:
                f.write("v "+" ".join(format(x,".17g") for x in v)+"\n")
            for uv in part.mesh.uv:
                f.write("vt "+" ".join(format(x,".17g") for x in uv)+"\n")
            for tri in part.mesh.faces:
                f.write("f "+" ".join(f"{int(i)+offset}/{int(i)+offset}" for i in tri)+"\n")
            offset+=len(part.mesh.vertices)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    recipe=CharacterRecipe()
    gear=EquipmentRecipe()
    _,_,maps=Editor().evaluate(EditorState(recipe=recipe,equipment=gear))
    materials=[]
    for name,m in maps.items():
        Image.fromarray(m.base_color).save(a.output/(name+".png"))
        materials.append(f"newmtl {name}\nKd 1 1 1\nmap_Kd {name}.png\n")
    materials.append("newmtl eye\nKd .65 .65 .60\n")
    (a.output/"materials.mtl").write_text("\n".join(materials),encoding="ascii")
    curl={digit:.55 for digit in DIGITS}
    rotations={k:v for digit,amount in curl.items() for k,v in finger_curl("r",digit,amount).items()}
    report={}
    for lod in ("near","mid","far"):
        c=build_character(recipe,lod=lod)
        c=equip_character(c,recipe,gear,lod=lod)
        c=detail_hands(c,recipe,lod=lod)
        c=add_garment_seams(c,lod=lod)
        points=pose_character(c,rotations)
        export_obj(a.output/(lod+".obj"),c,points)
        report[lod]={"parts":len(c.parts),"joints":len(c.skeleton.names),
                     "triangles":sum(len(p.mesh.faces) for p in c.parts.values())}
        if lod=="mid":
            preview(c,points,maps,yaw=20).save(a.output/"character.png")
            hand=Character({k:v for k,v in c.parts.items() if k.startswith("hand_r")},c.skeleton)
            preview(hand,points,maps,yaw=35,size=(480,480)).save(a.output/"hand.png")
    manifest={"version":1,"body":asdict(recipe),"equipment":asdict(gear),
              "detail_hands":{"gloves":True},"garment_seams":{"stitches":True},
              "right_hand_curl":curl,"lods":["near","mid","far"],"units":"m","up":"Y"}
    (a.output/"recipe.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))


if __name__=="__main__":
    main()
