# Organic mesh tools (experimental)

These headless tools extend AdaptiveCAD for game characters, garments,
organic housings and other variable cross-section shapes. The existing
Model → Loft and Sweep commands produce lists of primitives; this module
instead creates one indexed triangulated surface per loft. No changes to
the SDF kernel, command registration, existing GUI, or OCC paths.

- **Profile loft**: editable ordered cross-sections (height, X/Z centre,
  X/Z radii, superellipse power). Smoothstep interpolation between section
  parameters and explicit cap triangles. Metres, Y-up.
- **Cloth detail**: bounded radial wave displacement, vanishing at both end
  caps, with user-controlled amplitude, axial cycles and angular lobes.
  This is procedural surface detail, not a physical cloth simulation.
- **Mirror**: reflect about an axis-aligned plane, reverse triangle winding
  and make an independent editable copy.
- **Mesh report**: edge closure, non-manifold edges, inconsistent winding,
  degenerate triangles, signed volume and bounds.

Example from a checkout with NumPy installed:

    python -m examples.organic_loft_demo organic-demo
    python -m unittest discover -s tests -p test_organic_mesh.py -v

The demo creates a paired garment/limb shape at three LODs as OBJ, plus an
editable JSON recipe and topology reports. Choose a new output directory.
This is an API/CLI pilot, not a GUI tool or complete anatomical asset.
The inputs must be strictly increasing in Y; arbitrary paths, holes, varying
section rotations, open surfaces, UVs, smooth normals, seams, skin weights,
and general self-intersection checks are not implemented. Positive volume
and closed edges do not prove an arbitrary mesh is a valid CAD solid.
Deterministic reconstruction is tested within one NumPy environment;
cross-platform bitwise equality is not claimed. Existing Curve Memory
compression and shared archive publication are separate work.
