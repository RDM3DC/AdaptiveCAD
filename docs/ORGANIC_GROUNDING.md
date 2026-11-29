# Grounded motion experiment

Analytic two-bone IK solves the named mannequin hip/knee/ankle chain
for a world-space ankle target, pelvis at its rest orientation plus
translation, and a forward bend pole. Targets outside the strict
reach interval or singular pole configurations are rejected. Ankle
counter-rotation keeps the original foot orientation.

Grounded gait produces advancing root translation and stationary
stance-foot targets. Swing follows a smoothstep horizontal path with
squared-sine lift. Per-foot constant ground heights support a simple
uneven-height experiment, not mesh terrain sampling. Walk and run are
illustrative contact schedules, not physically simulated or measured
human gaits; run has no dynamic flight model. Foot locking is evaluated
on original rigid foot vertices, not the entire character envelope.
No hands IK, pelvis rotation, contact force, balance, joint-angle limits,
step obstacle avoidance, terrain normal alignment, or animation blending.

Run from repo root:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_grounding_demo grounding-demo

The demo records 241 samples per walk/run and flat/offset combination
(two cycles), reporting numerical ankle error, stance drift relative
to the first sample of each plant, sole-height error and penetration.
Both LBS and DQ foot results are checked by focused tests.
This experiment is separate from PR90's existing looping GLB clips:
the root advances across cycles, so it cannot simply be looped in
place without an engine root-motion contract. No change to GLB
animation, editor UI, existing game assets or engineering archive.
