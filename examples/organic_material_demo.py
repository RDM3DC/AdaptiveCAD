"""Export four procedural PBR texture sets, plus a painted fabric variant."""
import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PIL import Image

from adaptivecad.organic_material import (
    MaterialRecipe,
    generate_material,
    metallic_roughness_rgb,
    paint,
)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    report = {}
    recipes = {}
    for kind in ("skin","fabric","camouflage","painted_metal","painted_fabric"):
        recipe = MaterialRecipe(kind="fabric" if kind=="painted_fabric" else kind,
                                seed=42,size=256,wear=.65)
        maps = generate_material(recipe)
        brush = None
        if kind=="painted_fabric":
            brush = {"uv":[.5,.5],"radius":.22,"color":[.75,.6,.22],
                     "opacity":.9,"roughness":.65}
            maps = paint(maps,**brush)
        recipes[kind] = {"generator_version":1,"recipe":asdict(recipe),"brush":brush}
        raw = {"base_color":maps.base_color,"metallic_roughness":metallic_roughness_rgb(maps),
               "normal":maps.normal,"height":np.rint(maps.height*65535).astype(np.uint16)}
        total = 0
        hashes = {}
        for name,array in raw.items():
            dest = a.output/(kind+"-"+name+".png")
            Image.fromarray(array).save(dest)
            with Image.open(dest) as decoded:
                np.testing.assert_array_equal(np.asarray(decoded),array)
            total += dest.stat().st_size
            hashes[name] = hashlib.sha256(dest.read_bytes()).hexdigest()
        recipe_bytes = json.dumps(recipes[kind],sort_keys=True,separators=(",",":")).encode("utf8")
        report[kind] = {"png_bytes":total,"recipe_bytes":len(recipe_bytes),
                        "decoded_array_bytes":sum(x.nbytes for x in raw.values()),
                        "png_sha256":hashes}
    (a.output/"recipe.json").write_text(json.dumps(recipes,indent=2),encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({k:{x:v[x] for x in ("png_bytes","recipe_bytes","decoded_array_bytes")}
                      for k,v in report.items()}))


if __name__ == "__main__":
    main()
