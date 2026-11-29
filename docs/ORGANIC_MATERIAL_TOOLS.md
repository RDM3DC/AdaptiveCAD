# Organic material tools — experimental API

Procedural texture authoring, separate from the analytic CAD kernel and GUI.
Four repeat-wrapped presets: skin, woven fabric, camouflage and painted
metal. Each recipe names a preset, seed, resolution, wear and relief strength.
Seeded PCG64 value noise and periodic weave produce reproducible maps in a
fixed NumPy environment. Painted metal exposes metallic streaks; this is
not physically simulated wear or a measured material library.

Outputs base color (sRGB), roughness/metallic (linear uint8), scalar height
and tangent-space normals (+Y toward image top). Packed metallic-roughness
uses G=roughness and B=metallic, R=255 (no baked ambient occlusion).
Normal strength is a UV-space slope multiplier, not physical displacement.
UV brush wraps at seams and blends base color in linear light, optionally
painting roughness and metallic. It does not modify height or normals.

Run from repo root with NumPy and Pillow:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_material_demo material-demo

Exports 20 PNG maps across five variants, recipes, decoded pixel equality
checks and SHA-256 manifest/report. The report compares encoded PNG bytes
with compact recipe bytes, excluding shared generator code and runtime;
this is procedural regeneration, not arbitrary texture compression,
and does not imply cross-platform bit equality or VRAM savings. The
16-bit height PNG is quantized from the float64 generated field.

No UV unwrapping, 3D brush projection, PBR renderer, calibrated skin,
subsurface scattering, actual fabric simulation, image asset import,
GUI or game integration. Existing assets and engineering memory unchanged.
