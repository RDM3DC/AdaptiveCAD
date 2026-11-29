"""Export self-contained animated GLBs and construction recipe at three LODs."""
import json
from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path

from adaptivecad.organic_character import CharacterRecipe, build_character
from adaptivecad.organic_editor import Editor, EditorState
from adaptivecad.organic_equipment import EquipmentRecipe, equip_character
from adaptivecad.organic_glb import export_animated_glb
from adaptivecad.organic_hands import detail_hands
from adaptivecad.organic_motion import DURATIONS
from adaptivecad.organic_seams import add_garment_seams


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    recipe=CharacterRecipe()
    gear=EquipmentRecipe()
    _,_,maps=Editor().evaluate(EditorState(recipe=recipe,equipment=gear))
    manifest={"version":1,"body":asdict(recipe),"equipment":asdict(gear),
              "gloves":True,"stitches":True,"fps":30,"clips":DURATIONS,
              "lods":["near","mid","far"],"material_generator":"editor-v2"}
    encoded=json.dumps(manifest,sort_keys=True,separators=(",",":")).encode("utf-8")
    (a.output/"recipe.json").write_bytes(encoded)
    report={}
    for lod in manifest["lods"]:
        c=build_character(recipe,lod=lod)
        c=equip_character(c,recipe,gear,lod=lod)
        c=detail_hands(c,recipe,lod=lod)
        c=add_garment_seams(c,lod=lod)
        result=export_animated_glb(a.output/(lod+".glb"),c,maps)
        result["recipe_bytes"]=len(encoded)
        report[lod]=result
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))


if __name__=="__main__":
    main()
