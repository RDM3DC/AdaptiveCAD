# Organic skinning tools — experimental API

Extends PR83 with a 16-joint parent-ordered skeleton from mannequin
landmarks. Axis-angle quaternions use (w,x,y,z); local rest axes align
with world axes. Forward kinematics maps each bone's rest points into
the pose. Part-aware automatic weights blend upper and lower limbs in
a smooth band near the elbow/knee. Other parts bind rigidly. Same-height
corresponding clothing vertices can use the same weights.

Two implementations are available: linear blend skinning and normalized
dual-quaternion skinning (rigid transforms only; per-vertex hemisphere
alignment). The latter avoids one familiar collapse mode: in a controlled
equal-weight 90-degree twist of a 100mm ring around its centre, linear
blending predicts 70.71mm radius and dual-quaternion blending 100mm.
This is a cross-section control, not a general muscle/volume certificate.
DQ can bulge at bends. Weighting is tied to named mannequin parts and
the Y-axis bind pose. No fused skin, general automatic binding, joint
limits, IK, collision, foot locking, actual cloth or muscle physics,
continuous animation, GLB skin export or GPU benchmark.

Run:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_skinning_demo skinning-demo

Exports nine static OBJ poses (three LODs x three poses), a reproducible
recipe and twist report. Rest meshes stay unchanged; different instances
can reuse the same rest geometry and weights, but this implementation
expands output vertices. No memory compression or actual VRAM claim.
The existing visual v0.5 character attachment contract is not yet rebound.
No GUI/analytic metric change, engine merge or archive publication.
