"""Regression for integrated character assembly and texture-vertex skinning."""
import unittest

import numpy as np

from adaptivecad.organic_character import CharacterRecipe, build_character, pose_character
from adaptivecad.organic_face import FaceParameters
from adaptivecad.organic_skinning import axis_angle


class OrganicCharacterTests(unittest.TestCase):
    def test_all_lods_and_bind_pose(self):
        for lod in ("near","mid","far"):
            c=build_character(lod=lod)
            self.assertEqual(len(c.parts),16)
            self.assertEqual(len(c.skeleton.names),16)
            rest=pose_character(c)
            points=np.concatenate([p.mesh.vertices for p in c.parts.values()])
            self.assertAlmostEqual(points[:,1].min(),0)
            self.assertAlmostEqual(points[:,1].max(),1.78)
            for name,p in c.parts.items():
                np.testing.assert_allclose(rest[name],p.mesh.vertices,atol=1e-14)
                np.testing.assert_allclose(p.weights.sum(axis=1),1,atol=1e-15)
                self.assertTrue(np.all((p.mesh.uv>=0)&(p.mesh.uv<=1)))
                self.assertLess(p.mesh.faces.max(),len(p.mesh.vertices))

    def test_duplicate_vertices_share_weights_and_motion(self):
        c=build_character(lod="far")
        posed=pose_character(c,{"elbow_r":axis_angle([1,0,0],.7)})
        for name,p in c.parts.items():
            _,first,inv=np.unique(p.mesh.source_indices,return_index=True,return_inverse=True)
            np.testing.assert_array_equal(p.weights,p.weights[first][inv])
            np.testing.assert_allclose(posed[name],posed[name][first][inv],atol=1e-14)

    def test_face_variation_and_independent_pose(self):
        a=build_character(lod="far")
        b=build_character(CharacterRecipe(face=FaceParameters(nose=.8)),lod="far")
        self.assertGreater(np.max(np.abs(a.parts["head"].mesh.vertices
                                         -b.parts["head"].mesh.vertices)),.001)
        np.testing.assert_array_equal(a.parts["head"].mesh.faces,b.parts["head"].mesh.faces)
        p=pose_character(a,{"head":axis_angle([0,1,0],.5)})
        self.assertGreater(np.max(np.abs(p["head"]-a.parts["head"].mesh.vertices)),.01)
        np.testing.assert_allclose(p["leg_r"],a.parts["leg_r"].mesh.vertices,atol=1e-14)


if __name__=="__main__":
    unittest.main()
