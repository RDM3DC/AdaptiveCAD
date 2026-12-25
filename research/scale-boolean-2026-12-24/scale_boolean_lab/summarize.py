"""Add normalized query timings, shared-storage receipt, and tabular results."""
import benchmark as b, json, sys, hashlib, csv, numpy as np
r=json.loads((b.ROOT/'results.json').read_text()); shapes=b.build(1);defs=tuple((x,x.Volume()) for x in shapes)
p=np.random.default_rng(241226).uniform([-1,-1,-1],[11,7,5],(256,3))
for row in r['rows']:
    s=row['scale'];v=b.View(defs[-1],s);out,t=b.timed(lambda:v.contains(p*s),7);row['normalized_256_queries_ms']=t; assert np.array_equal(out,b.analytic(p)[-1])
r['storage']={'view_shallow_python_bytes':sys.getsizeof(b.View(defs[-1],1)), 'scale_float_shallow_bytes':sys.getsizeof(1.),'note':'Shallow sizes only; excludes shared definitions and allocator overhead.'}
(b.ROOT/'results.json').write_text(json.dumps(r,indent=2,allow_nan=False))
manifest={'base':'normalized_part.brep','sha256':hashlib.sha256((b.ROOT/'normalized_part.brep').read_bytes()).hexdigest(),'units':'mm','instances':[{'scale':x['scale']} for x in r['rows']]}
(b.ROOT/'instances.json').write_text(json.dumps(manifest,indent=2))
with (b.ROOT/'summary.csv').open('w') as f:
    w=csv.writer(f);w.writerow(['scale','cached_pass','direct_pass','materialized_pass','view_creation_us_three_stages','direct_build_ms','materialization_ms','normalized_256_queries_ms','circle_segments_absolute_10um','circle_segments_relative_1pct'])
    for x in r['rows']:w.writerow([x['scale'],all(c['pass_gate'] for c in x['cached']),x['direct']['pass_gate'],x['materialized']['pass_gate'],x['view_us'],x['direct'].get('build_ms',''),x['materialized'].get('transform_ms',''),x['normalized_256_queries_ms'],x['segments_absolute_10um'],x['segments_relative_1pct']])
