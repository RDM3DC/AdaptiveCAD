"""Build the equipped character, inspection renders and editable export."""
import argparse
import json
from pathlib import Path

from adaptivecad.organic_editor import Editor, EditorState, export_character, preview
from adaptivecad.organic_equipment import EquipmentRecipe, socket_positions


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    state=EditorState(lod="mid",equipment=EquipmentRecipe(),
                      angles={"elbow_r":-25.,"head":12.})
    editor=Editor()
    c,points,maps=editor.evaluate(state)
    for name,yaw,head in (("front",0,False),("side",90,False),("back",180,False),
                          ("head",20,True)):
        preview(c,points,maps,yaw=yaw,head_only=head).save(a.output/(name+".png"))
    export_character(a.output/"asset",state,editor)
    result={"parts":len(c.parts),"equipment_parts":sum(k.startswith("gear_") for k in c.parts),
            "triangles":sum(len(p.mesh.faces) for p in c.parts.values()),
            "sockets":{k:v.tolist() for k,v in socket_positions(c,state.equipment).items()}}
    (a.output/"report.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result))


if __name__=="__main__":
    main()
