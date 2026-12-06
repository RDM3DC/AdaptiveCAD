#!/usr/bin/env python3
"""Bounded AdaptiveCAD mesh runtime; no network, shell, user-specified output paths."""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import time
import zlib

import numpy as np

KERNEL_HEAD = 'da0f7e95ad2a2ee032531087e219a508ee7bb132'
KERNEL_BLOB = '23ecb1a01e5566f5230d08a2bf79ef5e9382a22e'
MAX_REQUEST = 65536
MAX_VERTICES = 50000
MAX_JOBS = 32  # per process, not a filesystem quota


def load_kernel():
    path = Path(__file__).resolve().parent / 'vendor' / 'organic_mesh.py'
    source = path.read_bytes()
    blob = hashlib.sha1(b'blob ' + str(len(source)).encode() + b'\0' + source).hexdigest()
    if blob != KERNEL_BLOB:
        raise RuntimeError('bundled AdaptiveCAD kernel blob mismatch')
    # Execute exactly the checked bytes, bypassing any stale bytecode cache.
    spec = importlib.util.spec_from_file_location('_adaptivecad_pinned_organic_mesh', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    exec(compile(source, str(path), 'exec'), module.__dict__)
    return module


kernel = load_kernel()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def decode(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError('duplicate JSON key')
            result[k] = v
        return result
    if len(raw) > MAX_REQUEST:
        raise ValueError('request too large')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))


def obj_keys(value, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError('unknown/missing fields or invalid object')


def number(v, lo, hi):
    if type(v) not in (int, float) or not lo <= v <= hi or not math.isfinite(v):
        raise ValueError('invalid numeric value')
    return float(v)


def integer(v, lo, hi):
    if type(v) is not int or not lo <= v <= hi:
        raise ValueError('invalid integer value')
    return v


def normalize(recipe):
    obj_keys(recipe, ('sections', 'sides', 'steps', 'fold_amplitude', 'fold_cycles', 'fold_lobes', 'mirror'), ('sections',))
    sections = recipe['sections']
    if not isinstance(sections, list) or not 2 <= len(sections) <= 64:
        raise ValueError('expected 2-64 sections')
    rows = []
    for row in sections:
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError('expected six-value section')
        rows.append([number(x, -100, 100) for x in row[:3]] + [number(x, 1e-5, 100) for x in row[3:5]] + [number(row[5], 1, 8)])
    result = dict(sections=rows, sides=integer(recipe.get('sides',48),8,256), steps=integer(recipe.get('steps',8),1,64),
                  fold_amplitude=number(recipe.get('fold_amplitude',0),0,.2), fold_cycles=integer(recipe.get('fold_cycles',3),1,32),
                  fold_lobes=integer(recipe.get('fold_lobes',5),1,32))
    if ((len(rows)-1)*result['steps']+1)*result['sides']+2 > MAX_VERTICES:
        raise ValueError('runtime vertex budget exceeded')
    if 'mirror' in recipe:
        m=recipe['mirror']; obj_keys(m, ('axis','plane'), ('axis','plane'))
        result['mirror'] = dict(axis=integer(m['axis'],0,2), plane=number(m['plane'],-100,100))
    return result


def canonical(mesh):
    v=np.asarray(mesh.vertices,dtype='<f8',order='C'); f=np.asarray(mesh.faces,dtype='<i4',order='C')
    return struct.pack('<II',len(v),len(f)) + v.tobytes() + f.tobytes()


def build(recipe):
    r=normalize(recipe)
    m=kernel.profile_loft(**{k:v for k,v in r.items() if k!='mirror'})
    if 'mirror' in r: m=kernel.mirror(m,**r['mirror'])
    stats=kernel.mesh_report(m)
    if any(stats[k] for k in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces')) or not stats['signed_volume']>0:
        raise ValueError('generated mesh failed closure/orientation/volume gate')
    return r,m,stats


def inspect(recipe):
    r,m,stats=build(recipe)
    return dict(kernel_commit=KERNEL_HEAD,kernel_blob=KERNEL_BLOB,units='m',axes='Y up',recipe=r,mesh=stats,geometry_sha256=sha(canonical(m)),
                limits='Indexed edge closure and orientation only; self-intersections and fabrication suitability not certified.')



def build_shell(recipe):
    """Closed material volume between two sampled loft skins (not a normal offset).

    Full sweep is an open-bore tube; a partial sweep has two angular end walls.
    Construct both skins using the pinned kernel, then join corresponding edges.
    """
    obj_keys(recipe, ('loft', 'radial_inset_m', 'start_index', 'arc_segments'), ('loft', 'radial_inset_m'))
    r = normalize(recipe['loft'])
    if r['fold_amplitude'] != 0:
        raise ValueError('shells do not support fold detail')
    sides = r['sides']
    rings = (len(r['sections']) - 1) * r['steps'] + 1
    if 2 * (rings * sides + 2) > MAX_VERTICES:
        raise ValueError('two-skin vertex budget exceeded')
    inset = number(recipe['radial_inset_m'], 1e-5, 100)
    start = integer(recipe.get('start_index', 0), 0, sides - 1)
    segments = integer(recipe.get('arc_segments', sides), 2, sides)
    full = segments == sides
    width = segments if full else segments + 1
    inner_sections = [row[:3] + [row[3] - inset, row[4] - inset, row[5]] for row in r['sections']]
    if min(min(row[3:5]) for row in inner_sections) < 1e-5:
        raise ValueError('radial inset leaves nonpositive or too-small inner radius')
    base = {k:v for k,v in r.items() if k != 'mirror'}
    select = (start + np.arange(width)) % sides
    outer = kernel.profile_loft(**base).vertices[:-2].reshape(rings, sides, 3)[:, select].reshape(-1,3)
    inner = kernel.profile_loft(**{**base, 'sections':inner_sections}).vertices[:-2].reshape(rings, sides, 3)[:, select].reshape(-1,3)
    n = len(outer)
    if 2*n > MAX_VERTICES:
        raise ValueError('shell vertex budget exceeded')
    faces = []
    # Outward-facing outer surface, reversed inner surface.
    for i in range(rings-1):
        for j in range(segments):
            a = i*width+j
            b = i*width+(j+1)%width
            c, d = b+width, a+width
            faces.extend(((a,d,c),(a,c,b),(a+n,c+n,d+n),(a+n,b+n,c+n)))
    # Close boundary edges of the two skins with consistently wound quads.
    def rim(a,b):
        faces.extend(((a,b,b+n),(a,b+n,a+n)))
    last=(rings-1)*width
    for j in range(segments):
        k=(j+1)%width
        rim(j,k)
        rim(last+k,last+j)
    if not full:
        for i in range(rings-1):
            rim((i+1)*width,i*width)
            rim(i*width+width-1,(i+1)*width+width-1)
    mesh=kernel.Mesh(np.vstack((outer,inner)),np.asarray(faces,dtype=np.int32))
    if 'mirror' in r: mesh=kernel.mirror(mesh,**r['mirror'])
    stats=kernel.mesh_report(mesh)
    if any(stats[k] for k in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces')) or not math.isfinite(stats['signed_volume']) or stats['signed_volume']<=0:
        raise ValueError('shell failed closure/orientation/volume gate')
    gaps=np.linalg.norm(outer-inner,axis=1)
    # This is correspondence spacing, not closest-surface or normal thickness.
    metrics={'radial_inset_m':inset,'sampled_pair_distance_min_m':float(gaps.min()),'sampled_pair_distance_max_m':float(gaps.max()),'sweep_degrees':360*segments/sides,'open_bore':full,'rings':rings,'vertices_per_skin':n}
    return {'loft':r,'radial_inset_m':inset,'start_index':start,'arc_segments':segments},mesh,stats,metrics


def inspect_shell(recipe):
    r,m,stats,metrics=build_shell(recipe)
    return dict(kernel_commit=KERNEL_HEAD,kernel_blob=KERNEL_BLOB,algorithm='sampled-shell/v1',units='m',axes='Y up',recipe=r,mesh=stats,shell=metrics,geometry_sha256=sha(canonical(m)),limits='Radial inset, not constant normal wall thickness. Indexed edge checks only; no self-intersection, structural or fabrication certification.')

def assembly_name(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 48 or
            not value.isascii() or not value[0].isalpha() or
            not all(c.isalnum() or c in '_-' for c in value)):
        raise ValueError('assembly names must be 1-48 ASCII letters/digits/_/- and start with a letter')
    return value


def normalize_transform(value):
    obj_keys(value, ('translation_m', 'rotation_deg', 'scale'))
    def triple(key, default, lo, hi):
        a = value.get(key, default)
        if not isinstance(a, list) or len(a) != 3:
            raise ValueError('transform vectors require three values')
        return [number(x, lo, hi) for x in a]
    return dict(translation_m=triple('translation_m', [0,0,0], -100, 100),
                rotation_deg=triple('rotation_deg', [0,0,0], -360, 360),
                scale=triple('scale', [1,1,1], .01, 10))


def transform_matrix(t):
    x,y,z=np.deg2rad(t['rotation_deg'])
    cx,cy,cz=np.cos([x,y,z]); sx,sy,sz=np.sin([x,y,z])
    rx=np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])
    ry=np.array([[cy,0,sy],[0,1,0],[-sy,0,cy]])
    rz=np.array([[cz,-sz,0],[sz,cz,0],[0,0,1]])
    return rz @ ry @ rx @ np.diag(t['scale'])


def assembly_gate(stats):
    if (any(stats[k] for k in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces'))
            or not math.isfinite(stats['signed_volume']) or stats['signed_volume'] <= 0):
        raise ValueError('assembly indexed closure/orientation/volume gate failed')


def build_assembly(recipe):
    """A stateless definition/instance graph, not a Boolean union or solid modeler."""
    obj_keys(recipe, ('components','instances'), ('components','instances'))
    components, instances = recipe['components'], recipe['instances']
    if not isinstance(components,list) or not 1<=len(components)<=16 or not isinstance(instances,list) or not 1<=len(instances)<=64:
        raise ValueError('assembly component/instance count out of range')
    definitions={}
    for row in components:
        obj_keys(row,('id','kind','recipe'),('id','kind','recipe'))
        key=assembly_name(row['id'])
        if key in definitions or row['kind'] not in ('loft','shell'):
            raise ValueError('duplicate component id or unsupported component kind')
        definitions[key]=row
    placements=[]; names=set(); counts={key:0 for key in definitions}
    for row in instances:
        obj_keys(row,('id','component','transform'),('id','component'))
        name,key=assembly_name(row['id']),assembly_name(row['component'])
        if name in names or key not in definitions:
            raise ValueError('duplicate instance or unknown component')
        names.add(name); counts[key]+=1
        placements.append(dict(id=name,component=key,transform=normalize_transform(row.get('transform',{}))))
    if not all(counts.values()): raise ValueError('unused component definition')
    # Only build each named source once. Budget expansion incrementally before copies.
    sources={}; normalized=[]; unique_bytes=0; vertices=0; faces=0
    for key,row in definitions.items():
        if row['kind']=='loft': r,m,s=build(row['recipe'])
        else: r,m,s,_=build_shell(row['recipe'])
        assembly_gate(s)
        vertices+=len(m.vertices)*counts[key]; faces+=len(m.faces)*counts[key]
        if vertices>MAX_VERTICES or faces>2*MAX_VERTICES:
            raise ValueError('expanded assembly vertex/triangle budget exceeded')
        raw=canonical(m); unique_bytes+=len(raw)
        sources[key]=(m,s,sha(raw))
        normalized.append(dict(id=key,kind=row['kind'],recipe=r))
    parts=[]; vv=[]; ff=[]; off=0; face_off=0; volume_sum=0.
    for row in placements:
        m,s,source_hash=sources[row['component']]; t=row['transform']
        v=m.vertices @ transform_matrix(t).T + np.asarray(t['translation_m'])
        if not np.isfinite(v).all() or np.abs(v).max()>1000:
            raise ValueError('transformed coordinates exceed assembly range')
        moved=kernel.Mesh(v,m.faces.copy()); st=kernel.mesh_report(moved); assembly_gate(st)
        expected=s['signed_volume']*math.prod(t['scale'])
        if not math.isclose(st['signed_volume'],expected,rel_tol=1e-7,abs_tol=1e-13):
            raise ValueError('transformed volume inconsistent with scale determinant')
        parts.append(dict(id=row['id'],component=row['component'],source_geometry_sha256=source_hash,
                          geometry_sha256=sha(canonical(moved)),vertex_range=[off,off+len(v)],
                          triangle_range=[face_off,face_off+len(m.faces)],mesh=st))
        vv.append(v); ff.append(m.faces+off); off+=len(v); face_off+=len(m.faces)
        volume_sum+=st['signed_volume']
    mesh=kernel.Mesh(np.concatenate(vv),np.concatenate(ff).astype(np.int32)); stats=kernel.mesh_report(mesh)
    assembly_gate(stats)
    if not math.isclose(stats['signed_volume'],volume_sum,rel_tol=1e-7,abs_tol=1e-13):
        raise ValueError('combined signed volume differs from sum of component volumes')
    candidates=[]
    for i,a in enumerate(parts):
        for b in parts[i+1:]:
            amin,amax=np.asarray(a['mesh']['bounds']); bmin,bmax=np.asarray(b['mesh']['bounds'])
            if np.all(np.minimum(amax,bmax)>=np.maximum(amin,bmin)):
                candidates.append([a['id'],b['id']])
    r=dict(components=normalized,instances=placements)
    metrics=dict(component_count=len(sources),instance_count=len(parts),instances=parts,
                 aabb_candidate_pairs=candidates,component_geometry_bytes=unique_bytes,
                 expanded_geometry_bytes=len(canonical(mesh)),recipe_bytes=len(encode(r)),
                 sum_component_signed_volume_m3=volume_sum,
                 limits='Each instance is independent. AABB candidates include touching bounds; no exact collision test, Boolean union or unique occupied volume. Logical bytes exclude transforms/runtime/cache/dependencies; not measured RAM savings.')
    return r,mesh,stats,metrics


def inspect_assembly(recipe):
    r,m,s,metrics=build_assembly(recipe)
    return dict(kernel_commit=KERNEL_HEAD,kernel_blob=KERNEL_BLOB,algorithm='sampled-assembly/v1',
                units='m',axes='Y up',recipe=r,mesh=s,assembly=metrics,geometry_sha256=sha(canonical(m)),
                limits='Indexed edge checks on independent components; not a fused solid, collision-free assembly or manufacturing certification.')


def edit_assembly(recipe, edit):
    # Pure recipe edit: no persistent mutation and no source file access.
    obj_keys(edit,('operation','id','transform','recipe'),('operation','id'))
    op=edit['operation']; key=assembly_name(edit['id'])
    before=inspect_assembly(recipe); r=before['recipe']
    if op=='place_instance' and set(edit)=={'operation','id','transform'}:
        matches=[row for row in r['instances'] if row['id']==key]
        if not matches: raise ValueError('unknown instance id')
        matches[0]['transform']=normalize_transform(edit['transform'])
    elif op=='replace_component' and set(edit)=={'operation','id','recipe'}:
        matches=[row for row in r['components'] if row['id']==key]
        if not matches: raise ValueError('unknown component id')
        matches[0]['recipe']=edit['recipe']
    else: raise ValueError('invalid assembly edit')
    after=inspect_assembly(r)
    after['previous_geometry_sha256']=before['geometry_sha256']
    after['changed_instances']=[b['id'] for a,b in zip(before['assembly']['instances'],after['assembly']['instances']) if a['geometry_sha256']!=b['geometry_sha256']]
    return after


def sample_profile(section, sides=64):
    """Use the actual loft kernel's first ring as a closed parametric profile."""
    if not isinstance(section,list) or len(section)!=6:
        raise ValueError('expected one six-value section')
    row=[number(x,-100,100) for x in section[:3]]+[number(x,1e-5,100) for x in section[3:5]]+[number(section[5],1,8)]
    sides=integer(sides,8,256)
    other=row.copy(); other[0]+=0.01
    m=kernel.profile_loft([row,other],sides=sides,steps=1)
    points=m.vertices[:sides]
    closed=np.vstack((points,points[:1]))
    residual=np.max(np.abs(np.sum(np.abs((points[:,[0,2]]-np.asarray(row)[[1,2]])/np.asarray(row)[[3,4]])**row[5],axis=1)-1))
    return {'kernel_commit':KERNEL_HEAD,'kernel_blob':KERNEL_BLOB,'units':'m','axes':'Y up','section':row,'sides':sides,'closed_polyline':closed.tolist(),'sampled_length_m':float(np.linalg.norm(np.diff(closed,axis=0),axis=1).sum()),'max_implicit_residual':float(residual),'scope':'Sampled kernel ring, not a native analytic CAD curve or exact arc length.'}


def inspect_indexed_mesh(vertices,faces):
    """Audit bounded inline geometry without opening user-controlled paths."""
    if not isinstance(vertices,list) or not 3<=len(vertices)<=2048 or not isinstance(faces,list) or not 1<=len(faces)<=4096:
        raise ValueError('inline mesh size budget exceeded')
    v=[]; f=[]
    for row in vertices:
        if not isinstance(row,list) or len(row)!=3: raise ValueError('expected vertex triples')
        v.append([number(x,-1000,1000) for x in row])
    for row in faces:
        if not isinstance(row,list) or len(row)!=3: raise ValueError('expected triangle index triples')
        f.append([integer(x,0,len(v)-1) for x in row])
    m=kernel.Mesh(np.asarray(v,dtype=np.float64),np.asarray(f,dtype=np.int32)); stats=kernel.mesh_report(m)
    gate=not any(stats[k] for k in ('boundary_edges','nonmanifold_edges','orientation_errors','degenerate_faces')) and stats['signed_volume']>0
    return {'kernel_commit':KERNEL_HEAD,'kernel_blob':KERNEL_BLOB,'declared_units':'m','mesh':stats,'geometry_sha256':sha(canonical(m)),'indexed_closed_positive_volume_gate':gate,'scope':'Indexed edge checks only; no welding, self-intersection, manifold vertex or manufacturing certification.'}


def obj_bytes(mesh):
    lines=['# AdaptiveCAD; metres; Y up\n']
    lines.extend('v '+' '.join(format(float(x),'.17g') for x in v)+'\n' for v in mesh.vertices)
    lines.extend('f '+' '.join(str(int(x)+1) for x in f)+'\n' for f in mesh.faces)
    return ''.join(lines).encode('ascii')


def verify_obj(raw, mesh):
    vertices=[]; faces=[]
    for line in raw.decode('ascii').splitlines():
        if line.startswith('v '): vertices.append([float(x) for x in line.split()[1:]])
        elif line.startswith('f '): faces.append([int(x)-1 for x in line.split()[1:]])
        elif not line.startswith('#'): raise ValueError('unexpected OBJ record')
    if not np.array_equal(vertices,mesh.vertices) or not np.array_equal(faces,mesh.faces): raise ValueError('OBJ round trip mismatch')
    return {'vertices_exact': True,'indices_exact':True}


def stl_bytes(mesh):
    # STL is unitless. Explicitly emit millimetres and document convention.
    tri=np.asarray(mesh.vertices[mesh.faces]*1000,dtype='<f4')
    a=tri.astype(np.float64)
    n=np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]); length=np.linalg.norm(n,axis=1)
    if not np.all(length>0): raise ValueError('float32 STL collapsed a triangle')
    n=n/length[:,None]
    record=np.dtype([('normal','<f4',(3,)),('corners','<f4',(3,3)),('attr','<u2')])
    data=np.zeros(len(tri),dtype=record); data['normal']=n; data['corners']=tri
    return b'AdaptiveCAD mesh; coordinates in mm; Y up'.ljust(80,b'\0')+struct.pack('<I',len(tri))+data.tobytes()


def verify_stl(raw,mesh):
    if len(raw)!=84+50*len(mesh.faces) or struct.unpack_from('<I',raw,80)[0]!=len(mesh.faces): raise ValueError('STL size/count mismatch')
    data=np.array([struct.unpack_from('<12fH',raw,84+50*i)[:12] for i in range(len(mesh.faces))]); corners=data[:,3:].reshape(-1,3,3)
    expected=mesh.vertices[mesh.faces]*1000
    if not np.array_equal(corners,expected.astype('<f4')): raise ValueError('STL corner mismatch')
    err=float(np.max(np.abs(corners-expected)))
    if not np.isfinite(data).all() or err>.05: raise ValueError('STL round trip precision exceeds .05 mm')
    return {'triangles':len(mesh.faces),'max_corner_error_mm':err,'float32_corners_exact':True}


def research():
    rows=[]; errors=[]
    for sides in (8,16,32,64,128,256):
        recipe={'sections':[[0,0,0,.1,.1,2],[1,0,0,.1,.1,2]],'sides':sides,'steps':1}
        start=time.perf_counter(); r,m,stats=build(recipe); dt=time.perf_counter()-start
        true=math.pi*.1**2
        polygon=sides*.1**2*math.sin(2*math.pi/sides)/2
        err=abs(stats['signed_volume']-true)/true; errors.append(err)
        if abs(stats['signed_volume']-polygon)>1e-12: raise ValueError('analytic polygon control mismatch')
        reconstructed=build(r)[1]; raw=canonical(m); rebuilt=canonical(reconstructed)
        if raw!=rebuilt: raise ValueError('same-environment reconstruction differs')
        rows.append(dict(sides=sides,triangles=stats['triangles'],relative_volume_error=err,polygon_volume_error=abs(stats['signed_volume']-polygon),
                         raw_geometry_bytes=len(raw),zlib_bytes=len(zlib.compress(raw,9)),recipe_bytes=len(encode(r)),reconstruction_exact=True,build_and_report_ms=dt*1000))
    if not all(a>b for a,b in zip(errors,errors[1:])) or errors[-1]>.001: raise ValueError('convergence control failed')
    return {'experiment':'cylinder convergence and deterministic recipe reconstruction','kernel_commit':KERNEL_HEAD,'kernel_blob':KERNEL_BLOB,'numpy':np.__version__, 'rows':rows,'passed':True,
            'limits':'Conventional Euclidean polygon approximation. Recipe excludes generator/dependencies. No physical memory, general Curve Memory or Adaptive Pi advantage claimed.'}


class Runtime:
    def __init__(self,workspace=None):
        self.workspace=Path(workspace).resolve(strict=True) if workspace is not None else None
        if self.workspace is not None and not self.workspace.is_dir(): raise ValueError('workspace must be an existing trusted directory')
        self.jobs=0

    def call(self,name,args):
        if name=='capabilities':
            obj_keys(args,()); return {'version':'1.6.2','kernel_commit':KERNEL_HEAD,'kernel_blob':KERNEL_BLOB,'numpy':np.__version__,'export_enabled':self.workspace is not None,'operations':['capabilities','inspect_loft','sample_profile','inspect_indexed_mesh','export_loft','research_sweep','inspect_shell','export_shell','inspect_assembly','edit_assembly','export_assembly'],'scope':'pinned organic mesh module; not full AdaptiveCAD GUI/OCC'}
        if name=='research_sweep': obj_keys(args,()); return research()
        if name=='inspect_loft': obj_keys(args,('recipe',),('recipe',)); return inspect(args['recipe'])
        if name=='sample_profile': obj_keys(args,('section','sides'),('section',)); return sample_profile(args['section'],args.get('sides',64))
        if name=='inspect_indexed_mesh': obj_keys(args,('vertices','faces'),('vertices','faces')); return inspect_indexed_mesh(args['vertices'],args['faces'])
        if name=='inspect_shell': obj_keys(args,('recipe',),('recipe',)); return inspect_shell(args['recipe'])
        if name=='inspect_assembly': obj_keys(args,('recipe',),('recipe',)); return inspect_assembly(args['recipe'])
        if name=='edit_assembly': obj_keys(args,('recipe','edit'),('recipe','edit')); return edit_assembly(args['recipe'],args['edit'])
        if name not in ('export_loft','export_shell','export_assembly'): raise ValueError('unknown tool')
        obj_keys(args,('recipe','formats'),('recipe','formats'))
        formats=args['formats']
        if not isinstance(formats,list) or not formats or len(formats)>2 or any(x not in ('obj','stl') for x in formats) or len(set(formats))!=len(formats): raise ValueError('formats must be distinct obj/stl')
        if self.workspace is None: raise ValueError('exports disabled; operator must configure trusted workspace')
        if self.jobs>=MAX_JOBS: raise ValueError('session export limit reached')
        metrics=None
        if name=='export_shell': r,m,stats,metrics=build_shell(args['recipe'])
        elif name=='export_assembly': r,m,stats,metrics=build_assembly(args['recipe'])
        else: r,m,stats=build(args['recipe'])
        files={}; ver={}
        for fmt in formats:
            data=obj_bytes(m) if fmt=='obj' else stl_bytes(m)
            ver[fmt]=verify_obj(data,m) if fmt=='obj' else verify_stl(data,m)
            files['model.'+fmt]=data
        files['recipe.json']=encode(r)+b'\n'
        report=dict(kernel_commit=KERNEL_HEAD,kernel_blob=KERNEL_BLOB,numpy=np.__version__,geometry_sha256=sha(canonical(m)),mesh=stats,units={'geometry':'m','obj':'m','stl':'mm (unitless format)'},axes='Y up',files={n:{'sha256':sha(b),'bytes':len(b)} for n,b in files.items()},validation=ver,scope='generated mesh only; no self-intersection, structural or printability certification')
        if name=='export_assembly': report.update(algorithm='sampled-assembly/v1',assembly=metrics,scope='independent indexed components; no Boolean union, collision or fabrication certification')
        elif metrics is not None: report.update(algorithm='sampled-shell/v1',shell=metrics,scope='generated radial-inset mesh only; no normal-thickness, self-intersection, structural or printability certification')
        job=Path(tempfile.mkdtemp(prefix='adaptivecad-',dir=self.workspace)); self.jobs+=1
        for n,b in files.items():
            with (job/n).open('xb') as stream: stream.write(b)
            if sha((job/n).read_bytes())!=report['files'][n]['sha256']: raise RuntimeError('disk readback failed')
        with (job/'report.json').open('xb') as stream: stream.write(encode(report)+b'\n')
        return {**report,'output_directory':str(job),'report_sha256':sha((job/'report.json').read_bytes())}


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('operation',choices=('capabilities','inspect_loft','sample_profile','inspect_indexed_mesh','export_loft','research_sweep','inspect_shell','export_shell','inspect_assembly','edit_assembly','export_assembly')); p.add_argument('--workspace'); a=p.parse_args()
    try:
        data=sys.stdin.buffer.read(MAX_REQUEST+1); result=Runtime(a.workspace).call(a.operation,decode(data) if data.strip() else {})
        print(json.dumps(result,indent=2,allow_nan=False)); return 0
    except (ValueError,OSError,RuntimeError,OverflowError,TypeError,RecursionError) as e:
        print(json.dumps({'status':'blocked','reason':str(e)})); return 1

if __name__=='__main__': sys.exit(main())
