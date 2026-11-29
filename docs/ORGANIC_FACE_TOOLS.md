# Organic face tools — experimental API

Build on the indexed loft from PR81 and anatomy tools from PR82.
`make_face(FaceParameters(...), sides=128, steps=16)` creates a local
25 cm head in metres, Y up and +Z forward, with chin Y=0.
Seven finite controls in [-1,1]: jaw, cheek, nose, lips, brow, smile, ears.
The head is one closed indexed loft with compactly supported radial relief.
Eyes and ears are four separate closed ellipsoid approximations.
Landmarks are provisional authoring references, not verified surface points.

Within a fixed LOD, connectivity is stable, so `morph_delta` exports vertex
offsets between parameter variants. The smile is a curved closed mouth groove;
there is no open mouth, teeth, eyelid articulation, skin rig or collision test.
No anatomical/photorealism validation, self-intersection certificate,
UVs/materials, GUI, actual SDF kernel edits, Curve Memory codec or archive
publication. Eyes and ears can overlap head; their visibility is not tested.

Run from the repo root with NumPy:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_face_demo face-demo

Outputs 12 OBJ models (4 variants x 3 LODs), three same-LOD smile morph arrays,
editable recipe and topology diagnostics. Use a fresh output directory.
The recipe and exact source pin can later be reviewed for engineering memory;
the file by itself is not an archive ingestion or a retrieval result.
