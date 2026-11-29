"""Generate an editable organic garment/limb prototype and OBJ mesh.

Run from the repo root: python -m examples.organic_loft_demo OUTPUT_DIR
"""
import argparse
import json
from pathlib import Path

from adaptivecad.organic_mesh import mesh_report, mirror, profile_loft


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    # A tapered trouser leg, separate from a complete character.
    sections = [
        [0.10, .14, 0.015, .058, .064, 2.4],
        [0.22, .14, 0.00, .070, .076, 2.0],
        [0.47, .15, .020, .086, .085, 2.2],
        [0.70, .15, -.005, .110, .104, 2.1],
        [0.92, .13, 0.00, .123, .122, 2.4],
    ]
    settings = {"fold_amplitude": .075, "fold_cycles": 5, "fold_lobes": 3}
    recipe = {"version": 1, "units": "m", "up": "Y", "sections": sections,
              "settings": settings, "mirror_axis": 0, "mirror_plane": 0}
    report = {}
    for label, sides, steps in (("near", 64, 16), ("mid", 32, 8), ("far", 16, 5)):
        mesh = profile_loft(sections, sides=sides, steps=steps, **settings)
        other = mirror(mesh)
        with (a.output / (label + ".obj")).open("x", encoding="ascii") as f:
            offset = 1
            for name, part in (("right", mesh), ("left", other)):
                f.write("o " + name + "\n")
                for v in part.vertices:
                    f.write("v " + " ".join(format(x, ".17g") for x in v) + "\n")
                for tri in part.faces:
                    f.write("f " + " ".join(str(int(x) + offset) for x in tri) + "\n")
                offset += len(part.vertices)
        report[label] = {"sides": sides, "steps": steps,
                         "right": mesh_report(mesh), "left": mesh_report(other)}
    (a.output / "recipe.json").write_text(json.dumps(recipe, indent=2), encoding="utf-8")
    (a.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
