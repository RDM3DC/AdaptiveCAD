# Organic animated GLB export (experimental)

Self-contained glTF 2.0 binary output for the equipped character, with
46 joints, inverse bind matrices, up to four normalized weights, normals,
UVs, embedded base color and metallic-roughness textures. Standard glTF
linear blend skinning is used, not the AdaptiveCAD dual-quaternion preview.
Normal maps are intentionally omitted until tangent-space parity is verified.

Four authored looping clips: walk, run, crouch, turn. The motion is in place;
turn oscillates rather than accumulating heading. No inverse kinematics,
ground contact lock, collision checks or biomechanical validation.
The exporter is headless; existing editor controls are unchanged.

    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_glb_demo animated-demo

Readback regression parses serialized accessors and hierarchy independently
and compares selected animation keys to the linear CPU reference. It does not
replace the official glTF validator, a viewer test or continuous-time
interpolation/deformation acceptance. The demo exports near/mid/far GLBs
and a shared compact construction recipe. Recipe byte counts exclude the
generator, dependency code and runtime; regeneration is not arbitrary
compression, and no cross-platform exact byte equality is claimed.
No engine integration, archive publication or change to the desktop's
pinned v0.5 static renderer work.
