"""Independent GLB byte readback, skin matrix and animation checks."""
import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from adaptivecad.organic_character import CharacterRecipe, build_character
from adaptivecad.organic_editor import Editor, EditorState
from adaptivecad.organic_equipment import EquipmentRecipe, equip_character
from adaptivecad.organic_glb import export_animated_glb
from adaptivecad.organic_hands import detail_hands
from adaptivecad.organic_motion import DURATIONS, clip_pose
from adaptivecad.organic_seams import add_garment_seams
from adaptivecad.organic_skinning import pose_transforms, skin


def read_glb(path):
    data=path.read_bytes()
    magic,version,length=struct.unpack_from("<4sII",data)
    assert (magic,version,length)==(b"glTF",2,len(data))
    size,kind=struct.unpack_from("<I4s",data,12)
    assert kind==b"JSON"
    doc=json.loads(data[20:20+size])
    offset=20+size
    count,kind=struct.unpack_from("<I4s",data,offset)
    assert kind==b"BIN\0" and offset+8+count==len(data)
    binary=data[offset+8:]
    assert doc["buffers"][0]["byteLength"]==len(binary)

    def get(index):
        a=doc["accessors"][index]
        v=doc["bufferViews"][a["bufferView"]]
        dtype={5126:"<f4",5125:"<u4",5123:"<u2"}[a["componentType"]]
        width={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}[a["type"]]
        assert v["byteOffset"]%4==0
        assert v["byteOffset"]+v["byteLength"]<=len(binary)
        return np.frombuffer(binary,dtype=dtype,count=a["count"]*width,
                             offset=v["byteOffset"]).reshape(-1,width)
    return doc,get,binary


def rotation_matrix(q):
    x,y,z,w=q/np.linalg.norm(q)
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                     [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                     [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])


class OrganicGlbTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        recipe=CharacterRecipe()
        c=build_character(recipe,lod="far")
        c=equip_character(c,recipe,lod="far")
        c=detail_hands(c,recipe,lod="far")
        cls.character=add_garment_seams(c,lod="far")
        _,_,maps=Editor().evaluate(EditorState(equipment=EquipmentRecipe()))
        cls.path=Path(cls.temp.name)/"character.glb"
        cls.report=export_animated_glb(cls.path,cls.character,maps,fps=20)
        cls.doc,get,cls.binary=read_glb(cls.path)
        cls.get=staticmethod(get)

    def test_serialized_geometry_skin_and_materials(self):
        c,doc,get=self.character,self.doc,self.get
        self.assertEqual(len(doc["meshes"]),59)
        self.assertEqual(len(doc["skins"][0]["joints"]),46)
        self.assertEqual(self.report["bytes"],self.path.stat().st_size)
        for m,(name,p) in zip(doc["meshes"],c.parts.items()):
            self.assertEqual(m["name"],name)
            primitive=m["primitives"][0]
            a=primitive["attributes"]
            np.testing.assert_array_equal(get(a["POSITION"]),p.mesh.vertices.astype(np.float32))
            np.testing.assert_array_equal(get(primitive["indices"]).ravel(),p.mesh.faces.ravel())
            np.testing.assert_allclose(get(a["NORMAL"]).astype(float).__pow__(2).sum(axis=1),
                                       1,atol=2e-7)
            np.testing.assert_allclose(get(a["TEXCOORD_0"])[:,1],1-p.mesh.uv[:,1],atol=1e-7)
            w=get(a["WEIGHTS_0"])
            j=get(a["JOINTS_0"])
            self.assertTrue(np.all(j<46))
            np.testing.assert_allclose(w.sum(axis=1),1,atol=1e-7)
            full=np.zeros_like(p.weights)
            np.put_along_axis(full,j,w,axis=1)
            np.testing.assert_allclose(full,p.weights,atol=1e-7)
        for image in doc["images"]:
            view=doc["bufferViews"][image["bufferView"]]
            self.assertEqual(self.binary[view["byteOffset"]:view["byteOffset"]+8],b"\x89PNG\r\n\x1a\n")

    def test_clip_key_loop_and_times(self):
        for animation in self.doc["animations"]:
            duration=DURATIONS[animation["name"]]
            for s in animation["samplers"]:
                time=self.get(s["input"]).ravel()
                values=self.get(s["output"])
                self.assertEqual(time[0],0)
                self.assertAlmostEqual(float(time[-1]),duration,places=6)
                self.assertTrue(np.all(np.diff(time)>0))
                self.assertEqual(len(time),len(values))
                np.testing.assert_array_equal(values[0],values[-1])

    def test_serialized_skin_matches_reference(self):
        c,doc,get=self.character,self.doc,self.get
        rig=c.skeleton
        ibm=get(doc["skins"][0]["inverseBindMatrices"]).reshape(-1,4,4).transpose(0,2,1)
        for animation in doc["animations"]:
            times=get(animation["samplers"][0]["input"])
            for k in (0,len(times)//3,len(times)//2,len(times)-1):
                translation=np.array([node["translation"] for node in doc["nodes"][1:47]])
                local=np.tile([0.,0.,0.,1.],(46,1))
                for channel in animation["channels"]:
                    target=channel["target"]
                    value=get(animation["samplers"][channel["sampler"]]["output"])[k]
                    if target["path"]=="rotation":
                        local[target["node"]-1]=value
                    else:
                        translation[target["node"]-1]=value
                world=[]
                for i,parent in enumerate(rig.parents):
                    mat=np.eye(4)
                    mat[:3,:3]=rotation_matrix(local[i])
                    mat[:3,3]=translation[i]
                    world.append(mat if parent<0 else world[parent]@mat)
                matrices=np.asarray(world)@ibm
                rotations,root=clip_pose(animation["name"],k/(len(times)-1),rig)
                transforms=pose_transforms(rig,rotations,root)
                for m,p in zip(doc["meshes"],c.parts.values()):
                    a=m["primitives"][0]["attributes"]
                    v=get(a["POSITION"]).astype(float)
                    j=get(a["JOINTS_0"])
                    w=get(a["WEIGHTS_0"]).astype(float)
                    homo=np.column_stack((v,np.ones(len(v))))
                    result=np.einsum("ni,nijk,nk->nj",w,matrices[j],homo)[:,:3]
                    expected=skin(p.mesh.vertices,p.weights,transforms,method="linear")
                    np.testing.assert_allclose(result,expected,atol=2e-6,rtol=0)

    def test_invalid_export_and_motion(self):
        with self.assertRaises(ValueError):
            export_animated_glb(self.path,self.character,{},fps=0)
        with self.assertRaises(ValueError):
            clip_pose("unknown",.2,self.character.skeleton)


if __name__=="__main__":
    unittest.main()
