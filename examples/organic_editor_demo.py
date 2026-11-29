"""Create inspection images and an editable posed character export."""
import argparse
from pathlib import Path

from adaptivecad.organic_editor import Editor, EditorState, export_character, preview


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    editor=Editor()
    state=EditorState(lod="mid",angles={"elbow_r":-45.,"head":15.})
    c,points,maps=editor.evaluate(state)
    for name,yaw,head in (("front",0,False),("side",90,False),("back",180,False),
                          ("face",15,True)):
        preview(c,points,maps,yaw=yaw,head_only=head).save(a.output/(name+".png"))
    export_character(a.output/"asset",state,editor)


if __name__=="__main__":
    main()
