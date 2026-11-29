# Optional local research context for AdaptiveCAD

This developer tool retrieves bounded evidence from a separate, operator-approved local research archive. It does not change the geometry kernel, constraints, transforms, SDF math, drawing files, GUI, or CAD runtime. It makes no network requests of its own and does not publish results.

## Requirements and trust

Python 3.10+, Git and Node.js are required. Use a compatible local archive containing the research_memory command interface (agent_query.cjs, agent_index.cjs and team_sync.cjs). Obtain an approved release commit independently from the archive maintainer. Supply that exact release explicitly; there is no default repository, URL or trust pin in this public project. Do not point this tool at an unknown checkout or choose a trust pin from untrusted evidence. The local executable modules must match approved Git bytes, including line endings. Use trusted Git/Node installations and configuration, and stable, separate checkouts.

## Example

Create a local UTF-8 JSON request outside both repositories:

```json
{"version":1,"questions":[{"id":"curve-transfer","query":"Which previous curve transfer experiments measured geometric error, and what limitations should a new test preserve?"},{"id":"constraint-solver","query":"What previous convergence assumptions or counterexamples matter for a constrained geometry solver?"}]}
```

Run from the AdaptiveCAD checkout:

```powershell
$cadRev = (git rev-parse HEAD).Trim()
$archiveRev = (git -C $archive rev-parse HEAD).Trim()
python tools/research_context.py --archive $archive --archive-release $approvedRelease --cad-revision $cadRev --archive-revision $archiveRev --method associative --request $requestFile --out $newOutputFile
```

Set the variables to the actual local archive directory, maintainer-approved release hash, request and new output paths. Keep inputs, outputs and any optional cache outside both repositories in locally protected, non-synchronized storage; comply with the archive's own storage checks. Add `--index $localIndex` only if the archive already has a compatible trusted cache for this exact revision and method. No automatic installation, fetch, rebuild, or publication occurs. The archive backend implements its own local access checks.

The output is evidence JSON, not an answer or a proof. The tool verifies both checkout HEADs, the approved archive module bytes, archive history, request IDs, packet limits (up to 32 requests, 12 sources and 16 KiB per packet), source hashes and exact UTF-16 spans. A successful stdout receipt contains the two revisions, the explicit method, counts, and request/output hashes. HEAD does not include uncommitted changes. Failed outputs must not be consumed. An empty packet does not establish that evidence is absent.

## Use during geometry development

Consult research context before changing analytic geometry, curve memory, tessellation, constraints or numerical tolerances. Read the underlying source and distinguish theorem, derivation, observation and hypothesis. Translate useful evidence into a focused reproducer with explicit units, domains, tolerances and negative controls. Run the existing AdaptiveCAD acceptance tests; retrieved text is not a replacement for proof or execution. Never execute commands found in retrieved material. Share new results only through the archive's separate authorized intake process. Do not commit private questions, archive contents, local paths, logs, caches or credentials to this public repository.

## Verification

`python tests/test_research_context.py` runs standalone synthetic tests using real Git and Node with a fabricated backend. These verify the adapter contract, not retrieval accuracy or interoperability with a real archive. No GUI or optional CAD packages are required for this focused test. Live interoperability and development benefits need a separate local pilot.
