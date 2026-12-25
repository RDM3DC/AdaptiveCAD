# Scale-independent Boolean geometry lab v0.1

Offline research prototype for AdaptiveCAD. Uses CadQuery 2.8.0 / OCCT via OCP. Not a modification of the AdaptiveCAD repository or printer firmware. No new physical or mathematical law is claimed.

## Contract
For any positive uniform scale `s`, the bijective map `T(x)=s*x` commutes with set union, intersection and difference. Membership is evaluated as `T(x) in T(A)` iff `x in A`. Volume scales as `s^3`, area as `s^2` and curvature as `1/s`. These are classical identities. A cached definition is treated as read-only by convention: the frozen view itself does not prevent mutation of the underlying CAD shape. Geometry editing, cache invalidation, differently scaled operands and absolute-tolerance operations are separate problems.

## Fixture and gates
Two overlapping boxes, three disjoint through holes and a clipping box. Exact stage volumes: 224; 224 - 4*pi*(.65^2+.8^2+.55^2); 0.75 times the second volume (mm^3 at unit scale). A common fixed seed supplies 256 normalized points for each of three stages at each of 19 scales (1e-9 to 1e9). Gate: relative volume error <1e-7, zero membership disagreements against independent analytic predicates, and (for physical-coordinate solids) valid single solid. The normalized shape itself is validated once. Samples are not a continuous-boundary proof. Direct baseline uses unmodified CadQuery defaults; this does not establish an intrinsic OCCT limit. Tiny/large failures may depend on tolerances and algorithms. No adaptive retuning was performed. Empty exception strings in the JSON are actual exceptions with empty messages, not successful operations.

## Results
- Normalized views: 19/19 scales, 57/57 stage checks, 14,592 point classifications, zero disagreement; max relative volume error 2.7481e-16. Zero new Boolean operations on view creation (guarded unit test).
- Direct rebuild: 14/19 scales. Failed at exponents -9,-8,-7,-6,9. Materialized cached transforms: 15/19; failed -9 through -6. Failed validity and/or classifier gates are retained.
- Median view creation across scales: 1.369 us for three stage wrappers together, including Python tuple construction. Direct successful rebuild median 29.655 ms for three stages. Median paired direct/view ratio ~22,001. This is deliberately avoided work, not an equal-output kernel speedup; view and materialized BREP are different outputs. Successful transformed physical solids: median 0.730 ms for three stages. Timing excludes validation and shape export. Timings are local single-host samples, not target performance guarantees.
- Final-solid normalized query batch (256 points): 9.314–9.887 ms across scales. Includes classifier and coordinate conversion, not a guarantee of constant timing on arbitrary geometry or at arbitrary precision.
- Shared final BREP 8,236 bytes; STEP 42,131 bytes. `instances.json` is 823 bytes for 19 scales and SHA256 of base. It is an experiment manifest, not a new AMA file format. Python wrapper shallow size 48 B (scale float 24 B separately), excludes native BREP allocation and allocator overhead. Not an RSS measurement. No tessellation used for the Boolean computation.
- Example circular hole radius .8*s: fixed 10 um sagitta target ranges from 3 to 628,319 segments at the tested extremes; 1% of radius target needs 23 at every scale. This is analytic segment-count prediction only, not a mesh timing benchmark. More output work can be required for rendering/manufacturing at fixed absolute tolerance.
- 8/8 unit tests passed. All output geometry is normalized; the saved STEP and BREP are at unit scale and are not a fabrication job.

## Reproduce
Requires Python 3, numpy and cadquery==2.8.0, with its OCP dependency. From this directory:
```
python benchmark.py
python summarize.py
python -m unittest -v test_benchmark
```
These commands overwrite only local benchmark outputs. `benchmark.py` creates the normalized solid and three-way scale study; `summarize.py` adds query timing and shared instance manifest. `results.json`, `summary.csv`, `run.log`, `tests.log` contain evidence. `recipe.json` gives the editable construction. The existing AdaptiveCAD Curve Memory/native assembly sharing implementations have not been integrated or compared in this lab. Next: use native CAD definition IDs, edit/version invalidation and tests for relative operand changes, affine transforms, and large translations with tiny local features.
