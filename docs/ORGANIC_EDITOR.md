# AdaptiveCAD experimental character editor

Standalone desktop window, not installed into the existing main GUI menu.
From an exact checkout with Python, NumPy, Pillow and Tk support:

    python -m adaptivecad.organic_editor_ui

Body and facial sliders, 11 pose controls, material preset/seed/wear,
three geometry LODs, camera orbit/elevation and face close-up.
A 150ms debounce batches changes; CPU preview is synchronous.
Rest asset is cached across pose and material edits. Recipe JSON contains
only versioned data and is validated on load. Save recipe or export a
posed textured OBJ into a new character-export subdirectory.

Headless verification:
    python -m unittest discover -s tests -p "test_organic*.py" -v
    python -m examples.organic_editor_demo editor-demo

The preview is flat shaded, approximate painter-order CPU rasterization
with per-triangle centroid diffuse texture samples; intersecting surfaces
can sort incorrectly. No PBR, GPU viewport, photorealism, cloth simulation,
animated GLB or seamless body. GUI requires a local desktop with Tk.
Headless tests verify editor logic, preview images and serialized export;
they are not a human usability test. The recipe is not the private
engineering memory archive. Existing renderer, game assets and approval
workflow are unchanged. Review before any merge.
