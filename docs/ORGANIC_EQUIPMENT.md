# Organic equipment workshop

Experimental extension of the standalone character editor. Gear tab:
enable equipment, individually toggle helmet/vest/pack/belt, set 0–4 front
pouches and adjust each group in XYZ metres (+/-80mm). Geometry uses closed
profile lofts and the existing seam-safe UV layout. Default assembly adds
25 named visual props to the 16-part mannequin. Helmet follows head;
vest and pack follow chest; belt follows pelvis. Base parts stay shared
and unchanged. Equipment uses rigid single-joint weights. Offset values
are rest-world axes relative to bone pivots and follow the pose.

Run from repo root with Python, NumPy, Pillow and Tk:
    python -m adaptivecad.organic_editor_ui

Headless:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_equipment_demo equipment-demo

Version 1 editor recipes remain readable and are emitted when no equipment
is selected. Version 2 recipes carry all equipment fields. OBJ export
includes equipment and diffuse texture references. The demo writes four
inspection views, recipe and posed asset; no game integration.

These are stylized visual assets, not verified protective designs. The
helmet is a solid loft, not a hollow shell. Vest panels, backpack, pouches
and straps overlap by design; no physical fitting or collision validation.
No detailed hands, stitched seams, cloth simulation, calibrated materials,
animated GLB export, interactive usability result or memory archive change.
The original engine character remains untouched.
