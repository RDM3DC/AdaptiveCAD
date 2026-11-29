"""Assemble a textured, posed character using the organic authoring APIs."""
import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PIL import Image

from adaptivecad.organic_character import CharacterRecipe, build_character, pose_character
from adaptivecad.organic_material import MaterialRecipe, generate_material, metallic_roughness_rgb
from adaptivecad.organic_skinning import axis_angle


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    recipe=CharacterRecipe()
    materials={"skin":"skin","camouflage":"camouflage","boot":"fabric"}
    mtl=[]
    for name,kind in materials.items():
        maps=generate_material(MaterialRecipe(kind=kind,seed=recipe.seed))
        Image.fromarray(maps.base_color).save(a.output/(name+"-color.png"))
        Image.fromarray(maps.normal).save(a.output/(name+"-normal.png"))
        Image.fromarray(metallic_roughness_rgb(maps)).save(a.output/(name+"-mr.png"))
        mtl.append(f"newmtl {name}\nKd 1 1 1\nmap_Kd {name}-color.png\n")
    mtl.append("newmtl eye\nKd 0.65 0.65 0.60\n")
    (a.output/"character.mtl").write_text("\n".join(mtl),encoding="ascii")
    report={}
    angles={"elbow_r":-.7,"hip_r":-.25,"knee_r":.4}
    for lod in ("near","mid","far"):
        c=build_character(recipe,lod=lod)
        for pose,rotations in (("rest",{}),("step",{k:axis_angle([1,0,0],v) for k,v in angles.items()})):
            positions=pose_character(c,rotations)
            with (a.output/(lod+"-"+pose+".obj")).open("x",encoding="ascii") as f:
                f.write("mtllib character.mtl\n")
                offset=1
                for name,part in c.parts.items():
                    f.write(f"o {name}\nusemtl {part.material}\n")
                    for v in positions[name]:
                        f.write("v "+" ".join(format(x,".17g") for x in v)+"\n")
                    for uv in part.mesh.uv:
                        f.write("vt "+" ".join(format(x,".17g") for x in uv)+"\n")
                    for tri in part.mesh.faces:
                        f.write("f "+" ".join(f"{int(x)+offset}/{int(x)+offset}" for x in tri)+"\n")
                    offset+=len(part.mesh.vertices)
        digest=hashlib.sha256()
        size=0
        for part in c.parts.values():
            for arr in (part.mesh.vertices,part.mesh.faces,part.mesh.uv,
                        part.mesh.source_indices,part.weights):
                raw=np.ascontiguousarray(arr,dtype=arr.dtype.newbyteorder("<")).tobytes()
                digest.update(raw)
                size+=len(raw)
        report[lod]={"parts":len(c.parts),"vertices":sum(len(p.mesh.vertices) for p in c.parts.values()),
                     "triangles":sum(len(p.mesh.faces) for p in c.parts.values()),
                     "rest_array_bytes":size,"rest_array_sha256":digest.hexdigest()}
    manifest={"version":1,"character":asdict(recipe),"poses_x_radians":{"rest":{},"step":angles},
              "material_presets":materials,"lods":["near","mid","far"],
              "units":"m","up":"Y","forward":"+Z"}
    (a.output/"recipe.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))


if __name__=="__main__":
    main()
