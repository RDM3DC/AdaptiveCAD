"""Export three LODs of posed mannequins and a controlled twist comparison."""
import argparse
import json
from pathlib import Path

import numpy as np

from adaptivecad.organic_anatomy import mannequin
from adaptivecad.organic_skinning import (
    axis_angle,
    deform_body,
    mannequin_skeleton,
    pose_transforms,
    skin,
)
from examples.organic_anatomy_demo import obj


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    # Angles are authored demonstration poses, not a physically grounded gait.
    angles = {
        "rest": {},
        "step": {"hip_r":-.4,"knee_r":.55,"hip_l":.3,"knee_l":.15,
                 "shoulder_r":.25,"elbow_r":-.4,"shoulder_l":-.25,"elbow_l":-.4},
        "bend": {"hip_r":-.7,"hip_l":-.7,"knee_r":1.4,"knee_l":1.4,
                 "elbow_r":-1.2,"elbow_l":-1.2},
    }
    for label,sides,steps in (("near",64,16),("mid",32,8),("far",16,4)):
        body = mannequin(sides=sides,steps=steps)
        rig = mannequin_skeleton(body)
        for pose,values in angles.items():
            transforms = pose_transforms(rig,{k:axis_angle([1,0,0],v) for k,v in values.items()})
            obj(a.output/(label+"-"+pose+".obj"),deform_body(body,rig,transforms))
    theta = np.arange(64)*2*np.pi/64
    ring = np.column_stack((.1*np.cos(theta),np.zeros(64),.1*np.sin(theta)))
    transforms = (np.array([axis_angle([0,1,0],0),axis_angle([0,1,0],np.pi/2)]),
                  np.zeros((2,3)))
    report = {"rest_radius_m":.1}
    for method in ("linear","dual_quaternion"):
        posed = skin(ring,np.full((64,2),.5),transforms,method=method)
        report[method+"_mean_radius_m"] = float(np.linalg.norm(posed,axis=1).mean())
    recipe = {"version":1,"units":"m","up":"Y","forward":"+Z",
              "poses_x_radians":angles,"method":"dual_quaternion",
              "joints":list(rig.names),"parents":list(rig.parents),
              "rest_pivots":rig.pivots.tolist(),
              "lods":{"near":[64,16],"mid":[32,8],"far":[16,4]}}
    (a.output/"recipe.json").write_text(json.dumps(recipe,indent=2),encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
