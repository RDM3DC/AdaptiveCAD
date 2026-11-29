"""Generate a parameterized mannequin and 3 LODs, plus a fitting sample."""
import argparse
import json
from pathlib import Path

from adaptivecad.organic_anatomy import fitted_layer, mannequin, sculpt
from adaptivecad.organic_mesh import mesh_report


def obj(path, parts):
    with path.open("x", encoding="ascii") as f:
        offset = 1
        for name, mesh in parts.items():
            f.write("o " + name + "\n")
            for v in mesh.vertices:
                f.write("v " + " ".join(format(x, ".17g") for x in v) + "\n")
            for tri in mesh.faces:
                f.write("f " + " ".join(str(int(x)+offset) for x in tri) + "\n")
            offset += len(mesh.vertices)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--height", type=float, default=1.78)
    p.add_argument("--build", type=float, default=1)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    report = {}
    recipe = {"version": 1, "height": a.height, "build": a.build, "units": "m",
              "up": "Y", "forward": "+Z", "lods": {}}
    for label, sides, steps in (("near",64,16),("mid",32,8),("far",16,4)):
        body = mannequin(height=a.height, build=a.build, sides=sides, steps=steps)
        obj(a.output / (label + ".obj"), body.parts)
        report[label] = {k: mesh_report(v) for k,v in body.parts.items()}
        recipe["lods"][label] = {"sides": sides, "steps": steps}
    recipe["landmarks"] = body.landmarks
    sections = [[0,0,0,.08,.065,2],[.25,0,0,.11,.08,2.2],[.5,0,0,.07,.06,2]]
    inner, outer = fitted_layer(sections, radial_clearance=.008)
    center = outer.vertices[40]
    modified = sculpt(outer, center, .05, [0,0,.006])
    obj(a.output / "garment-fitting.obj", {"inner": inner, "outer": outer,
                                          "sculpted_outer": modified})
    recipe["fitting_sample"] = {"sections": sections, "clearance": .008,
                                 "brush_center": center.tolist(), "brush_radius": .05,
                                 "brush_displacement": [0,0,.006]}
    (a.output / "recipe.json").write_text(json.dumps(recipe, indent=2), encoding="utf-8")
    (a.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: sum(m["triangles"] for m in v.values()) for k,v in report.items()}))


if __name__ == "__main__":
    main()
