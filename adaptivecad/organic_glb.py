"""Self-contained glTF 2.0 binary export of named organic character parts.

Uses standard linear blend skinning, with inverse bind matrices for the
rest-aligned hierarchy. No proprietary DQ extension or engine integration.
"""
import io
import json
import struct
from pathlib import Path

import numpy as np
from PIL import Image

from adaptivecad.organic_material import metallic_roughness_rgb
from adaptivecad.organic_motion import DURATIONS, clip_pose
from adaptivecad.organic_skinning import pose_transforms


class _Binary:
    def __init__(self):
        self.data=bytearray()
        self.views=[]
        self.accessors=[]

    def view(self,data,target=None):
        self.data.extend(b"\0"*((-len(self.data))%4))
        result={"buffer":0,"byteOffset":len(self.data),"byteLength":len(data)}
        if target is not None:
            result["target"]=target
        self.data.extend(data)
        self.views.append(result)
        return len(self.views)-1

    def accessor(self,values,kind,component=5126,*,target=None,bounds=False):
        dtype={5126:"<f4",5125:"<u4",5123:"<u2"}[component]
        a=np.ascontiguousarray(values,dtype=dtype)
        result={"bufferView":self.view(a.tobytes(),target),"componentType":component,
                "count":len(a),"type":kind}
        if bounds:
            result["min"]=np.atleast_1d(a.min(axis=0)).tolist()
            result["max"]=np.atleast_1d(a.max(axis=0)).tolist()
        self.accessors.append(result)
        return len(self.accessors)-1


def _normals(mesh):
    """Smooth welded-source normals, including duplicated UV seams."""
    v,f=mesh.vertices,mesh.faces
    normal=np.zeros((int(mesh.source_indices.max())+1,3))
    tri=v[f]
    cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    for i in range(3):
        np.add.at(normal,mesh.source_indices[f[:,i]],cross)
    normal=normal[mesh.source_indices]
    length=np.linalg.norm(normal,axis=1,keepdims=True)
    if np.any(length<1e-15):
        raise ValueError("degenerate normal")
    return normal/length


def _weights(part,n):
    w=np.asarray(part.weights,dtype=float)
    if (w.shape!=(len(part.mesh.vertices),n) or not np.isfinite(w).all()
            or np.any(w<0) or not np.allclose(w.sum(axis=1),1,atol=1e-10,rtol=0)
            or np.any(np.count_nonzero(w,axis=1)>4)):
        raise ValueError("expected normalized weights with at most four influences")
    order=np.argsort(-w,axis=1,kind="stable")[:,:4]
    values=np.take_along_axis(w,order,axis=1)
    if n<4:
        order=np.pad(order,((0,0),(0,4-n)))
        values=np.pad(values,((0,0),(0,4-n)))
    return order,values


def export_animated_glb(path,character,maps,*,fps=30):
    """Write one GLB with four clips and embedded PBR textures.

    Geometry, bind matrices and animation keys use float32. Joint indices
    are unsigned shorts. The input character remains unchanged.
    """
    if type(fps) is not int or not 10<=fps<=60:
        raise ValueError("fps must be 10..60")
    rig=character.skeleton
    pose_transforms(rig)  # validate the hierarchy
    n=len(rig.names)
    b=_Binary()
    doc={"asset":{"version":"2.0","generator":"AdaptiveCAD organic GLB v1"},
         "scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"name":"Character","children":[1]}],
         "meshes":[],"skins":[],"animations":[],"materials":[],"images":[],
         "textures":[],"samplers":[{"magFilter":9729,"minFilter":9729,"wrapS":10497,"wrapT":10497}]}
    for i,name in enumerate(rig.names):
        parent=rig.parents[i]
        translation=rig.pivots[i] if parent<0 else rig.pivots[i]-rig.pivots[parent]
        node={"name":name,"translation":translation.tolist()}
        children=[j+1 for j,p in enumerate(rig.parents) if p==i]
        if children:
            node["children"]=children
        doc["nodes"].append(node)
    ibm=np.tile(np.eye(4),(n,1,1))
    ibm[:,:3,3]=-rig.pivots
    inverse=b.accessor(ibm.transpose(0,2,1).reshape(n,16),"MAT4")
    doc["skins"].append({"joints":list(range(1,n+1)),"skeleton":1,"inverseBindMatrices":inverse})

    def texture(array):
        stream=io.BytesIO()
        Image.fromarray(array).save(stream,format="PNG")
        doc["images"].append({"bufferView":b.view(stream.getvalue()),"mimeType":"image/png"})
        doc["textures"].append({"sampler":0,"source":len(doc["images"])-1})
        return len(doc["textures"])-1

    materials={}
    for name in sorted({p.material for p in character.parts.values()}):
        if name=="eye":
            pbr={"baseColorFactor":[.65,.65,.60,1.],"metallicFactor":0.,"roughnessFactor":.55}
        else:
            m=maps[name]
            pbr={"baseColorTexture":{"index":texture(m.base_color)},
                 "metallicRoughnessTexture":{"index":texture(metallic_roughness_rgb(m))},
                 "metallicFactor":1.,"roughnessFactor":1.}
        # Normal textures deliberately not attached: tangent-space parity
        # across the mirrored UV islands has not been validated.
        materials[name]=len(doc["materials"])
        doc["materials"].append({"name":name,"pbrMetallicRoughness":pbr})

    for name,part in character.parts.items():
        m=part.mesh
        joints,weights=_weights(part,n)
        uv=m.uv.copy()
        uv[:,1]=1-uv[:,1]  # glTF image origin is upper-left
        attrs={"POSITION":b.accessor(m.vertices,"VEC3",target=34962,bounds=True),
               "NORMAL":b.accessor(_normals(m),"VEC3",target=34962),
               "TEXCOORD_0":b.accessor(uv,"VEC2",target=34962),
               "JOINTS_0":b.accessor(joints,"VEC4",5123,target=34962),
               "WEIGHTS_0":b.accessor(weights,"VEC4",target=34962)}
        indices=b.accessor(m.faces.reshape(-1),"SCALAR",5125,target=34963)
        doc["meshes"].append({"name":name,"primitives":[{"attributes":attrs,"indices":indices,
                                                       "material":materials[part.material]}]})
        doc["nodes"][0]["children"].append(len(doc["nodes"]))
        doc["nodes"].append({"name":name+"_mesh","mesh":len(doc["meshes"])-1,"skin":0})

    for name,duration in DURATIONS.items():
        count=round(duration*fps)+1
        times=np.linspace(0,duration,count)
        poses=[clip_pose(name,i/(count-1),rig) for i in range(count)]
        time=b.accessor(times,"SCALAR",bounds=True)
        animation={"name":name,"samplers":[],"channels":[]}

        def channel(node,path,values,kind):
            index=len(animation["samplers"])
            animation["samplers"].append({"input":time,"output":b.accessor(values,kind),
                                          "interpolation":"LINEAR"})
            animation["channels"].append({"sampler":index,"target":{"node":node,"path":path}})

        root=np.asarray([rig.pivots[0]+p[1] for p in poses])
        channel(1,"translation",root,"VEC3")
        for i,joint in enumerate(rig.names):
            q=np.asarray([p[0].get(joint,[1.,0.,0.,0.]) for p in poses])
            if np.all(q==[1.,0.,0.,0.]):
                continue
            for j in range(1,len(q)):
                if np.dot(q[j-1],q[j])<0:
                    q[j]*=-1
            channel(i+1,"rotation",q[:,[1,2,3,0]],"VEC4")
        doc["animations"].append(animation)
    b.data.extend(b"\0"*((-len(b.data))%4))
    doc["bufferViews"]=b.views
    doc["accessors"]=b.accessors
    doc["buffers"]=[{"byteLength":len(b.data)}]
    js=json.dumps(doc,separators=(",",":"),allow_nan=False).encode("utf-8")
    js+=b" "*((-len(js))%4)
    total=12+8+len(js)+8+len(b.data)
    with Path(path).open("xb") as f:
        f.write(struct.pack("<4sII",b"glTF",2,total))
        f.write(struct.pack("<I4s",len(js),b"JSON"))
        f.write(js)
        f.write(struct.pack("<I4s",len(b.data),b"BIN\0"))
        f.write(b.data)
    return {"bytes":total,"parts":len(character.parts),"joints":n,
            "clips":{a["name"]:len(a["channels"]) for a in doc["animations"]}}
