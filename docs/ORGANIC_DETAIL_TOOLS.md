# Organic character details — seams, stitching and hands

New reusable geometry tools on the equipment-workshop branch:
- path_tube: capped circular sweep along a polyline, projected local frames
  and seam-safe UV correspondence.
- stitch_dashes: equally spaced arc-length stitch pieces with explicit
  interval records. Retains path corners lying inside a stitch.
- add_garment_seams: one longitudinal seam and optional stitch run on each
  arm/leg of the named mannequin. Uses existing limb weight function.
- detail_hands: replaces the two original simple hands with palms and ten
  finger lofts. Adds thirty joints after the existing sixteen; original
  non-hand mesh data stays shared, old weights padded with zeros.
- finger_curl: individual 0..1 flexion controls using existing quaternion
  skinning. Thumb is simplified; no anatomical opposition or limits.

Combined default equipped mannequin has 59 named components and 46 joints.
Run with NumPy/Pillow from repo root:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_detail_demo detail-demo

Exports three textured posed OBJ LODs, two inspection renders and recipe/
counts. The recipe is for this demo, not an editor v1/v2 recipe. These APIs
are headless and are not yet added to the editor UI. Seam placement is
approximate; there is no cloth simulation, continuous skin union, collision
checking, self-intersection certification or anatomical/visual acceptance.
No animated GLB, runtime benchmark, memory publication or existing engine
asset replacement. The extra geometry increases expanded mesh storage.
