"""Focused seam geometry and articulated hand tests."""
import unittest

import numpy as np

from adaptivecad.organic_character import CharacterRecipe, build_character, pose_character
from adaptivecad.organic_equipment import equip_character
from adaptivecad.organic_hands import DIGITS, detail_hands, finger_curl
from adaptivecad.organic_mesh import Mesh, mesh_report
from adaptivecad.organic_seams import add_garment_seams, path_tube, stitch_dashes


def welded_report(mesh):
    src = mesh.source_indices
    _, first = np.unique(src, return_index=True)
    return mesh_report(Mesh(mesh.vertices[first], src[mesh.faces]))


class OrganicDetailTests(unittest.TestCase):
    def assert_closed(self, mesh):
        r = welded_report(mesh)
        for key in ("boundary_edges", "nonmanifold_edges", "orientation_errors", "degenerate_faces"):
            self.assertEqual(r[key], 0, key)
        self.assertGreater(r["signed_volume"], 0)

    def test_tube_topology_and_radius(self):
        p = np.array([[0.,0,0],[0,.1,0],[.03,.2,0]])
        m = path_tube(p,radius=.003,sides=16)
        self.assert_closed(m)
        for i in range(len(p)):
            mask = (m.source_indices>=i*16)&(m.source_indices<(i+1)*16)
            np.testing.assert_allclose(np.linalg.norm(m.vertices[mask]-p[i],axis=1),
                                       .003,atol=1e-14)
        self.assertTrue(np.all((m.uv>=0)&(m.uv<=1)))

    def test_stitches_arc_length_and_components(self):
        result = stitch_dashes([[0,0,0],[0,.1,0]],spacing=.01,length=.004)
        self.assertEqual(len(result.intervals),10)
        np.testing.assert_allclose(np.diff(result.intervals,axis=1),.004,atol=1e-14)
        np.testing.assert_allclose(np.diff(result.intervals[:,0]),.01,atol=1e-14)
        self.assert_closed(result.mesh)
        self.assertEqual(len(result.mesh.faces),10*32)
        corner = stitch_dashes([[0,0,0],[0,.045,0],[.03,.085,0]],
                              spacing=.02,length=.014)
        self.assert_closed(corner.mesh)

    def test_seams_on_all_lods_and_limb_weights(self):
        for lod in ("far","mid","near"):
            base = build_character(lod=lod)
            detailed = add_garment_seams(base,lod=lod)
            self.assertEqual(len(detailed.parts),24)
            self.assertEqual(len(base.parts),16)
            for name,p in detailed.parts.items():
                if not name.startswith(("seam_","stitch_")):
                    self.assertIs(p,base.parts[name])
                    continue
                self.assert_closed(p.mesh)
                np.testing.assert_allclose(p.weights.sum(axis=1),1,atol=1e-14)
                allowed = (("shoulder","elbow") if "_arm_" in name else ("hip","knee"))
                active = {base.skeleton.names[i] for i in np.flatnonzero(p.weights.max(axis=0))}
                self.assertTrue(active <= {k+"_"+name[-1] for k in allowed})

    def test_hand_topology_and_bind_pose(self):
        recipe = CharacterRecipe()
        base = build_character(recipe,lod="far")
        detailed = detail_hands(base,recipe,lod="far")
        self.assertEqual(len(detailed.parts),26)
        self.assertEqual(len(detailed.skeleton.names),46)
        self.assertEqual(detailed.skeleton.names[:16],base.skeleton.names)
        self.assertEqual(len(base.skeleton.names),16)
        posed = pose_character(detailed)
        for name,p in detailed.parts.items():
            self.assertEqual(p.weights.shape[1],46)
            np.testing.assert_allclose(p.weights.sum(axis=1),1,atol=1e-14)
            np.testing.assert_allclose(posed[name],p.mesh.vertices,atol=1e-14)
            if name.startswith("hand_"):
                self.assert_closed(p.mesh)
        for digit in DIGITS:
            r = detailed.parts["hand_r_"+digit].mesh
            l = detailed.parts["hand_l_"+digit].mesh
            np.testing.assert_allclose(l.vertices,r.vertices*[-1,1,1],atol=1e-14)
        np.testing.assert_array_equal(detailed.parts["torso"].weights[:,:16],
                                      base.parts["torso"].weights)

    def test_one_finger_curl_isolation_and_wrist_inheritance(self):
        recipe = CharacterRecipe()
        c = detail_hands(build_character(recipe,lod="far"),recipe,lod="far")
        rest = pose_character(c)
        posed = pose_character(c,finger_curl("r","index",.7))
        self.assertGreater(np.max(abs(posed["hand_r_index"]-rest["hand_r_index"])),.02)
        for name in c.parts:
            if name!="hand_r_index":
                np.testing.assert_allclose(posed[name],rest[name],atol=1e-14)
        moved = pose_character(c,root_translation=(1,2,3))
        for name in c.parts:
            np.testing.assert_allclose(moved[name],rest[name]+[1,2,3],atol=1e-14)

    def test_full_equipped_character_composition(self):
        recipe = CharacterRecipe()
        base = build_character(recipe,lod="far")
        c = equip_character(base,recipe,lod="far")
        c = detail_hands(c,recipe,lod="far")
        c = add_garment_seams(c,lod="far")
        self.assertEqual(len(c.parts),59)
        rotations = finger_curl("r","middle",.4)
        posed = pose_character(c,rotations)
        for name,p in c.parts.items():
            self.assertTrue(np.isfinite(posed[name]).all())
            self.assertEqual(posed[name].shape,p.mesh.vertices.shape)
            self.assertEqual(p.weights.shape[1],46)

    def test_invalid_paths_and_controls(self):
        for points in ([[0,0,0],[0,0,0]],[[0,0,0],[0,1,0],[0,0,0]]):
            with self.assertRaises(ValueError):
                path_tube(points)
        with self.assertRaises(ValueError):
            stitch_dashes([[0,0,0],[0,1,0]],spacing=.001,length=.002)
        with self.assertRaises(ValueError):
            finger_curl("r","index",1.1)
        with self.assertRaises(ValueError):
            finger_curl("l","unknown",.5)


if __name__ == "__main__":
    unittest.main()
