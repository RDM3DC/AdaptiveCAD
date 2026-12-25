# Independent Boolean scaling — normalized CSG DAG lab

## Purpose
Follow-up to scale_boolean_lab. Independently scale the two additive boxes, three cylindrical cutters and clipping box around fixed centers, in normalized millimetres. Retain unchanged subtrees. This is an experimental standalone CadQuery/OpenCascade prototype, not an installed AdaptiveCAD engine change.

## Method
The DAG is `body = a union b; cutters01 = c0 union c1; cutters = cutters01 union c2; cut = body minus cutters; final = cut intersect clip`. Each node has an exact parameter/dependency key and a bounded 8-entry LRU. A candidate operates on staged cache maps and only publishes after validating its nonempty, positive-volume result. The lab accepts valid disconnected solids so that topology transitions are visible; the existing single-solid production policy would need separate consideration. Shape handles are treated as read-only; this is a sequential model, not thread-safe or durable rollback. Empty output is rejected by application policy, not because an empty Boolean is mathematically invalid. The independent implicit membership evaluator uses exact Boolean predicates away from boundaries.

The workload is declared in benchmark.py: initial build, individual operand edits, hot repeated rollback and 12 seeded mixed edits. Fresh baseline uses the identical DAG and CAD kernel, but no cross-edit cache. Both timings include result validation. A 320-point deterministic uniform sample per edit compares both B-reps to the independent analytic predicate; checks also include solid/face/edge/vertex counts, volume relative difference (<1e-9), bounding-box error (<1e-7 mm), CAD validity and five global-scale query round trips. Topology signature counts are not proof of topological equivalence; sparse membership probes do not prove equality throughout space. The failed-transaction check is separate. Timing is one desktop run in fixed order, not a hard real-time guarantee or comparison against an optimized commercial CAD engine. No tessellation is used by the lab's construction or membership methods; exported B-rep/STEP models are native surfaces.

## Executed results
- 70/70 edit cases passed, 16 adjacent signature changes, 10 distinct signatures; valid outputs included 1, 2 and 3 solids.
- Full rebuild 350 Boolean calls vs incremental 154 (56% avoided); primitive builds 420 vs 105 (75% avoided).
- 28/70 edits required zero Boolean calls. In the 24 rollback requests, 22 required zero calls; 7 calls total vs 120 fresh calls (94.17% avoided).
- Clip-only group: 4 vs 25 calls, including one repeat. All-new mixed group: 60 vs 60 calls, incremental overhead slightly higher.
- Total measured build + validation time 2490.55 ms fresh vs 1392.39 ms incremental (44.09% reduction); rollback group 796.47 vs 108.26 ms. Median individual case 34.07 vs 25.68 ms.
- 22,400 points per implementation, zero mismatches; 112,000 analytic global-scale round-trip checks, zero mismatches; identical reported volumes and bounds vs fresh reference. Finite sampled agreement, not exact numerical proof.
- Peak retained cache entries 88 (11 nodes x 8); not a measured byte/RSS budget. Cache miss after eviction may require rebuilding.
- Invalid/empty transaction rejected and active entry/cache keys retained. 13/13 focused tests passed, including STEP/BREP round-trips.

## Reproduce
Requires Python, numpy, cadquery (with its OCP bindings). See results.json for actual environment. `python benchmark.py` then `python -m unittest -v test_engine`. No hardware, network or external service is accessed by these scripts. `summary.csv` provides per-case counters and timings; `results.json` retains all parameters, signatures and gate outcomes. `recipe_examples.json` defines four exported cases. `example_10.step` contains the enlarged third cutter and disconnected pieces.

## Limits and next work
The demonstrated improvement is ordinary dependency caching plus normalized CSG; not evidence of unique mathematical novelty. Only exact previously evaluated states and unchanged subtrees are reused. Changes to all leaves require rebuilding the entire materialized result, and topology change must not be suppressed. The five global-scale probes test normalized analytic membership only, not physically scaled B-rep exports or absolute tolerance. For further improvement, compare balanced vs sequential trees, geometric locality and certified disjoint edits, plus byte-bounded cache admission. No GitHub/production plugin update performed.
