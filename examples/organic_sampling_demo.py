"""Export a UV-unwrapped adaptive garment sample with an authored material."""
import argparse
import json
from pathlib import Path

from PIL import Image

from adaptivecad.organic_material import MaterialRecipe, generate_material
from adaptivecad.organic_mesh import mesh_report, profile_loft
from adaptivecad.organic_sampling import adaptive_loft, loft_uv

SECTIONS=[[.1,.14,0,.058,.064,2.4],[.25,.14,0,.058,.064,2.4],
          [.48,.15,.02,.086,.085,2.2],[.7,.15,-.005,.11,.104,2.1],
          [.92,.13,0,.123,.122,2.4]]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    report={}
    settings={}
    maps=generate_material(MaterialRecipe(kind="camouflage",seed=42))
    Image.fromarray(maps.base_color).save(a.output/"camouflage.png")
    (a.output/"garment.mtl").write_text("newmtl garment\nKd 1 1 1\nmap_Kd camouflage.png\n",encoding="ascii")
    for label,sides,tolerance in (("near",64,.00025),("mid",32,.001),("far",16,.003)):
        result=adaptive_loft(SECTIONS,sides=sides,tolerance=tolerance)
        uv=loft_uv(result.mesh,sides)
        with (a.output/(label+".obj")).open("x",encoding="ascii") as f:
            f.write("mtllib garment.mtl\nusemtl garment\n")
            for v in uv.vertices:
                f.write("v "+" ".join(format(x,".17g") for x in v)+"\n")
            for t in uv.uv:
                f.write("vt "+" ".join(format(x,".17g") for x in t)+"\n")
            for tri in uv.faces:
                f.write("f "+" ".join(f"{int(x)+1}/{int(x)+1}" for x in tri)+"\n")
        baseline=profile_loft(SECTIONS,sides=sides,steps=64)
        report[label]={"adaptive":mesh_report(result.mesh),"uniform64_triangles":len(baseline.faces),
                       "uv_vertices":len(uv.vertices),"sampled_error_m":result.estimated_error,
                       "stations":result.stations.tolist()}
        settings[label]={"sides":sides,"tolerance":tolerance}
    (a.output/"recipe.json").write_text(json.dumps({"version":1,"sections":SECTIONS,
        "lods":settings,"material":{"kind":"camouflage","seed":42}},indent=2),encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({k:{"adaptive_triangles":v["adaptive"]["triangles"],
                          "uniform64_triangles":v["uniform64_triangles"],
                          "sampled_error_m":v["sampled_error_m"]} for k,v in report.items()}))


if __name__=="__main__":
    main()
