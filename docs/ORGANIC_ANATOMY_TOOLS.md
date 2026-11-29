# Organic anatomy tools — experimental API

Extends organic mesh PR81. Three independent building blocks:

- mannequin(height, build, sides, steps): 12 overlapping closed profile-loft
  parts, 16 named joint landmarks; metres, Y-up, +Z forward. Height and build
  scale independently. Not a fused or anatomically validated body.
- sculpt(mesh, center, radius, displacement): compact-support cubic falloff,
  vertex displacement capped to one quarter radius; copies topology and input
  vertices. No remeshing or intersection prevention.
- fitted_layer(sections, radial_clearance, sides, steps): corresponding
  closed inner/outer radial envelopes with exact sampled radial clearance.
  Caps remain coplanar; not a true normal offset or wearable shell, and
  clearance does not imply nearest-surface separation. Sculpting after fit
  does not preserve clearance automatically.

Run from repo root with NumPy:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_anatomy_demo anatomy-demo

Outputs OBJ at 3 LODs, joint landmarks, recipe, per-part mesh diagnostics,
and separate fitting example. No GUI or actual rig, animation, textures,
self-intersection checking, AdaptiveCAD analytic metric changes or memory
archive modifications. Existing character assets and engine pins are intact.
