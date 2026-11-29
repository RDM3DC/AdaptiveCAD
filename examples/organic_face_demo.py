"""Export parameterized face variants and same-LOD expression morphs."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from adaptivecad.organic_face import FaceParameters, make_face, morph_delta
from adaptivecad.organic_mesh import mesh_report
from examples.organic_anatomy_demo import obj


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    variants = {
        "neutral": FaceParameters(),
        "broad": FaceParameters(jaw=.8, cheek=.7, brow=.5),
        "narrow": FaceParameters(jaw=-.8, cheek=-.6, nose=.4, ears=-.4),
        "smile": FaceParameters(smile=1, lips=.3),
    }
    report = {}
    for label, sides, steps in (("near",128,16),("mid",64,8),("far",32,4)):
        base = make_face(sides=sides, steps=steps)
        for name, params in variants.items():
            face = make_face(params, sides=sides, steps=steps)
            prefix = label+"-"+name
            obj(a.output/(prefix+".obj"), face.parts)
            report[prefix] = {key: mesh_report(mesh) for key,mesh in face.parts.items()}
            if name == "smile":
                np.save(a.output/(prefix+"-head-delta.npy"),
                        morph_delta(base.parts["head"], face.parts["head"]),
                        allow_pickle=False)
    recipe = {"version":1, "units":"m", "up":"Y", "forward":"+Z",
              "origin":"chin", "variants":{k:asdict(v) for k,v in variants.items()},
              "lods":{"near":[128,16],"mid":[64,8],"far":[32,4]},
              "landmarks":base.landmarks}
    (a.output/"recipe.json").write_text(json.dumps(recipe, indent=2), encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k:sum(v["triangles"] for v in value.values())
                      for k,value in report.items()}))


if __name__ == "__main__":
    main()
