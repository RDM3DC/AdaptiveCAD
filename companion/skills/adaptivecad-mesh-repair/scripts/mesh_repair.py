"""Conservative exact-coordinate binary STL cleanup; no hole filling or welding."""
import argparse, hashlib, json, math, struct
from collections import defaultdict, deque
from pathlib import Path
import numpy as np

def repair(data):
    if len(data)<84 or len(data)>32*1024*1024: raise ValueError('binary STL size')
    n=struct.unpack_from('<I',data,80)[0]
    if not 0<n<=150000 or len(data)!=84+50*n: raise ValueError('binary STL count')
    faces=[]; seen=set(); dup=deg=0
    for r in struct.iter_unpack('<12fH',data[84:]):
        if not all(math.isfinite(x) for x in r[:12]): raise ValueError('nonfinite input')
        f=tuple(tuple(r[i:i+3]) for i in (3,6,9)); a,b,c=map(np.array,f)
        if len(set(f))<3 or not np.any(np.cross(b-a,c-a)): deg+=1;continue
        key=tuple(sorted(f))
        if key in seen: dup+=1;continue
        seen.add(key);faces.append(f)
    if not faces: raise ValueError('empty mesh')
    edges=defaultdict(list); links=defaultdict(list)
    for i,f in enumerate(faces):
        for a,b in zip(f,f[1:]+f[:1]): edges[tuple(sorted((a,b)))].append((i,a<b))
        for j,v in enumerate(f): links[v].append((f[(j+1)%3],f[(j+2)%3]))
    if any(len(x)!=2 for x in edges.values()): raise ValueError('open or nonmanifold edge; no repair promoted')
    for pairs in links.values():
        g=defaultdict(set)
        for a,b in pairs:g[a].add(b);g[b].add(a)
        if any(len(x)!=2 for x in g.values()):raise ValueError('nonmanifold vertex link')
        visited=set();q=[next(iter(g))]
        while q:
            a=q.pop()
            if a not in visited:visited.add(a);q.extend(g[a]-visited)
        if len(visited)!=len(g):raise ValueError('disconnected vertex link')
    adj=defaultdict(list)
    for (i,a),(j,b) in edges.values():adj[i].append((j,a==b));adj[j].append((i,a==b))
    flips={0:False};q=deque([0])
    while q:
        i=q.popleft()
        for j,d in adj[i]:
            v=flips[i]^d
            if j in flips:
                if flips[j]!=v:raise ValueError('nonorientable mesh')
            else:flips[j]=v;q.append(j)
    if len(flips)!=len(faces):raise ValueError('multiple shells; nesting unresolved')
    origin=np.array(faces[0][0]); volume=math.fsum(float(np.dot(np.array(a)-origin,np.cross(np.array(b)-origin,np.array(c)-origin)))/6*(-1 if flips[i] else 1) for i,(a,b,c) in enumerate(faces))
    if not math.isfinite(volume) or volume==0:raise ValueError('zero or invalid volume')
    invert=volume<0; out=bytearray(b'AdaptiveCAD exact cleanup'.ljust(80,b'\0')+struct.pack('<I',len(faces)))
    for i,(a,b,c) in enumerate(faces):
        if flips[i]^invert:b,c=c,b
        normal=np.cross(np.array(b)-a,np.array(c)-a);normal/=np.linalg.norm(normal)
        out.extend(struct.pack('<12fH',*normal,*a,*b,*c,0))
    return bytes(out),dict(input_triangles=n,output_triangles=len(faces),duplicates_removed=dup,zero_area_removed=deg,winding_flips=sum(v^invert for v in flips.values()),retained_vertex_displacement=0,positive_signed_volume=abs(volume),input_sha256=hashlib.sha256(data).hexdigest(),output_sha256=hashlib.sha256(out).hexdigest(),scope='Exact retained triangles; single closed orientable edge and vertex manifold screen; no self-intersection or fabrication certification')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('output',type=Path);p.add_argument('--units',required=True,choices=['mm','cm','m','in','ft']);a=p.parse_args()
    try:
        with a.source.open('rb') as f:data=f.read(32*1024*1024+1)
        out,r=repair(data);r['units']=a.units
        with a.output.open('xb') as f:f.write(out)
        print(json.dumps(r));return 0
    except (ValueError,OSError) as e:print(json.dumps({'blocked':str(e)}));return 1
if __name__=='__main__':raise SystemExit(main())
