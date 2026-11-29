# Organic sampling and UV mapping — experimental API

adaptive_loft uses the existing smoothstep superellipse profile parameterization
and recursively samples each axial interval at quarter/mid/three-quarter points.
Original profile sections remain represented; an unmet tolerance at max depth
fails explicitly. Tolerance is a sampled axial chord error in metres, NOT
a certified Hausdorff bound. Angular resolution stays fixed per loft. Does not
currently apply cloth folds, arbitrary paths or local angular refinement.

loft_uv accepts canonical welded loft connectivity and returns a textured
indexed mesh with duplicated seams/cap rims, separate cap islands, and
source_indices mapping to the original mesh. This supports exact propagation
of source vertex positions and skin weights to duplicated texture vertices.
UVs use bottom-left origin, side V=.5..1, caps in lower half. Side is linear
in height/ring index, not an equal-area or general-purpose UV unwrap. The
atlas has no texture dilation, and UV islands can distort.

Run from repo root:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_sampling_demo sampling-demo

The demo compares adaptive sampling to a fixed 64-steps-per-section baseline
(not an equal-error optimized uniform baseline), exports textured OBJ/MTL at
three LODs, a camouflage PNG, JSON recipe and diagnostics. No GUI, full
character assembly, GLB animation, runtime performance or archive publication.
