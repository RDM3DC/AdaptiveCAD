"""Equipment assembly, rigid attachments and recipe compatibility."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from adaptivecad.organic_character import CharacterRecipe, build_character, pose_character
from adaptivecad.organic_editor import (
    Editor,
    EditorState,
    decode_state,
    encode_state,
    export_character,
)
from adaptivecad.organic_equipment import EquipmentRecipe, equip_character, socket_positions
from adaptivecad.organic_mesh import Mesh, mesh_report
from adaptivecad.organic_skinning import axis_angle


class OrganicEquipmentTests(unittest.TestCase):
    def test_all_lods_and_welded_topology(self):
        for lod in ("far","mid","near"):
            recipe=CharacterRecipe()
            base=build_character(recipe,lod=lod)
            c=equip_character(base,recipe,lod=lod)
            self.assertEqual(len(base.parts),16)
            self.assertEqual(len(c.parts),41)
            self.assertIs(base.skeleton,c.skeleton)
            for name,p in c.parts.items():
                if name in base.parts:
                    self.assertIs(p,base.parts[name])
                    continue
                src=p.mesh.source_indices
                _,first=np.unique(src,return_index=True)
                welded=Mesh(p.mesh.vertices[first],src[p.mesh.faces])
                r=mesh_report(welded)
                for k in ("boundary_edges","orientation_errors","nonmanifold_edges","degenerate_faces"):
                    self.assertEqual(r[k],0,(name,k))
                self.assertGreater(r["signed_volume"],0)
                self.assertTrue(np.all((p.mesh.uv>=0)&(p.mesh.uv<=1)))
                np.testing.assert_array_equal(p.weights.sum(axis=1),1)
                self.assertEqual(np.count_nonzero(p.weights),len(p.mesh.vertices))

    def test_offsets_and_socket_positions(self):
        recipe=CharacterRecipe(height=1.9,build=1.1)
        base=build_character(recipe,lod="far")
        gear=EquipmentRecipe()
        a=equip_character(base,recipe,gear,lod="far")
        offset=(.02,-.01,.03)
        adjusted=replace(gear,helmet_offset=offset)
        b=equip_character(base,recipe,adjusted,lod="far")
        for name in a.parts:
            delta=np.asarray(offset) if name.startswith(("gear_helmet","gear_earcup")) else np.zeros(3)
            np.testing.assert_allclose(b.parts[name].mesh.vertices,a.parts[name].mesh.vertices+delta,
                                       atol=1e-14)
        self.assertEqual(set(socket_positions(base,gear)),{"helmet","vest","pack","belt"})
        np.testing.assert_allclose(socket_positions(base,adjusted)["helmet"],
                                   socket_positions(base,gear)["helmet"]+offset,atol=1e-14)

    def test_rigid_motion_and_unaffected_groups(self):
        recipe=CharacterRecipe()
        c=equip_character(build_character(recipe,lod="far"),recipe,lod="far")
        rest=pose_character(c)
        pose=pose_character(c,{"head":axis_angle([0,1,0],.8)})
        for name in c.parts:
            if name.startswith(("gear_helmet","gear_earcup")):
                self.assertGreater(np.max(np.abs(pose[name]-rest[name])),.005)
                np.testing.assert_allclose(np.linalg.norm(pose[name][1:]-pose[name][0],axis=1),
                                           np.linalg.norm(rest[name][1:]-rest[name][0],axis=1),
                                           atol=1e-14)
            elif name.startswith("gear_"):
                np.testing.assert_allclose(pose[name],rest[name],atol=1e-14)

    def test_group_switches_and_pouch_count(self):
        recipe=CharacterRecipe()
        base=build_character(recipe,lod="far")
        for count in range(5):
            gear=EquipmentRecipe(helmet=False,pack=False,belt=False,pouch_count=count)
            c=equip_character(base,recipe,gear,lod="far")
            self.assertEqual(len(c.parts),16+6+2*count)
            self.assertEqual(sum(k.startswith("gear_front_pouch") for k in c.parts),count)
        c=equip_character(base,recipe,EquipmentRecipe(False,False,False,False),lod="far")
        self.assertEqual(set(c.parts),set(base.parts))

    def test_recipe_versions_and_export(self):
        editor=Editor()
        old=EditorState()
        self.assertEqual(decode_state(encode_state(old)),old)
        self.assertIn('"version": 1',encode_state(old))
        state=replace(old,equipment=EquipmentRecipe(helmet_offset=(.01,0.,0.),pouch_count=2))
        self.assertIn('"version": 2',encode_state(state))
        self.assertEqual(decode_state(encode_state(state)),state)
        c,_,maps=editor.evaluate(state)
        self.assertEqual(len(c.parts),39)
        self.assertIn("gear",maps)
        with tempfile.TemporaryDirectory() as root:
            out=Path(root)/"gear"
            export_character(out,state,editor)
            self.assertEqual(decode_state((out/"recipe.json").read_text()),state)
            self.assertIn("o gear_helmet",(out/"character.obj").read_text())
            self.assertTrue((out/"gear.png").is_file())
        original,_,_=editor.evaluate(old)
        self.assertEqual(len(original.parts),16)

    def test_invalid_equipment(self):
        recipe=CharacterRecipe()
        base=build_character(recipe,lod="far")
        for bad in (EquipmentRecipe(pouch_count=5),EquipmentRecipe(helmet=1),
                    EquipmentRecipe(pack_offset=(.09,0,0)),EquipmentRecipe(belt_offset=(0,0))):
            with self.assertRaises(ValueError):
                equip_character(base,recipe,bad,lod="far")


if __name__=="__main__":
    unittest.main()
