"""Measure sampled contact-target motion on actual mannequin foot geometry."""
import argparse
import json
from pathlib import Path

import numpy as np

from adaptivecad.organic_character import build_character
from adaptivecad.organic_grounding import ankle_errors, grounded_gait
from adaptivecad.organic_skinning import pose_transforms, skin


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    c=build_character(lod="far")
    report={}
    for kind in ("walk","run"):
        for label,ground in (("flat",(0.,0.)),("offset",(.045,-.025))):
            max_error=max_drift=max_penetration=max_stance_height=0.
            previous={}
            samples=[]
            contacts=0
            for phase in np.linspace(0,2,241):
                s=grounded_gait(c.skeleton,phase,kind=kind,ground=ground)
                max_error=max(max_error,max(ankle_errors(c.skeleton,s).values()))
                transforms=pose_transforms(c.skeleton,s.rotations,s.root_translation)
                frame={"phase":float(phase),"root":s.root_translation.tolist(),"feet":{}}
                for side,height in zip(("r","l"),ground):
                    p=c.parts["foot_"+side]
                    v=skin(p.mesh.vertices,p.weights,transforms,method="linear")
                    floor=float(v[:,1].min())
                    max_penetration=max(max_penetration,height-floor)
                    if s.stance[side]:
                        contacts+=1
                        max_stance_height=max(max_stance_height,abs(floor-height))
                        if side in previous:
                            max_drift=max(max_drift,float(np.linalg.norm(v-previous[side],axis=1).max()))
                        else:
                            previous[side]=v
                    else:
                        previous.pop(side,None)
                    frame["feet"][side]={"ankle":s.targets[side].tolist(),"stance":bool(s.stance[side]),
                                         "sole_y":floor}
                samples.append(frame)
            key=kind+"-"+label
            report[key]={"frames":len(samples),"stance_foot_frames":contacts,
                         "max_ankle_error_m":max_error,"max_plant_drift_m":max_drift,
                         "max_penetration_m":max_penetration,
                         "max_stance_height_error_m":max_stance_height}
            (args.output/(key+".json")).write_text(json.dumps(samples),encoding="utf-8")
    (args.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))


if __name__=="__main__":
    main()
