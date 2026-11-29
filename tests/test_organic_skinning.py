"""Regression tests for hierarchy, skin weights and rigid blend methods."""
import unittest

import numpy as np

from adaptivecad.organic_anatomy import mannequin
from adaptivecad.organic_skinning import (
    Skeleton,
    axis_angle,
    deform_body,
    mannequin_skeleton,
    part_weights,
    pose_transforms,
    skin,
)


class OrganicSkinningTests(unittest.TestCase):
    def setUp(self):
        self.body = mannequin(sides=16, steps=4)
        self.rig = mannequin_skeleton(self.body)

    def test_rest_pose_and_weight_sums(self):
        transforms = pose_transforms(self.rig)
        for name, mesh in self.body.parts.items():
            w = part_weights(self.rig, name, mesh.vertices)
            self.assertTrue(np.all(w >= 0))
            np.testing.assert_allclose(w.sum(axis=1), 1, atol=1e-15)
            self.assertLessEqual(np.count_nonzero(w, axis=1).max(), 2)
            for method in ("linear", "dual_quaternion"):
                np.testing.assert_allclose(skin(mesh.vertices, w, transforms, method=method),
                                           mesh.vertices, atol=1e-14)

    def test_hierarchy_pivot_and_child_motion(self):
        rig = Skeleton(("root", "child"), (-1, 0), np.array([[0.,0,0],[0,1,0]]))
        transforms = pose_transforms(rig, {"root":axis_angle([0,0,1],np.pi/2),
                                           "child":axis_angle([0,0,1],np.pi/2)})
        points = np.array([[0.,1,0],[0,2,0]])
        w = np.array([[0.,1],[0,1]])
        expected = [[-1,0,0],[-1,-1,0]]
        for method in ("linear", "dual_quaternion"):
            np.testing.assert_allclose(skin(points,w,transforms,method=method),
                                       expected, atol=1e-14)

    def test_root_translation(self):
        for method in ("linear", "dual_quaternion"):
            result = deform_body(self.body,self.rig,pose_transforms(
                self.rig,root_translation=(2,3,4)),method=method)
            for name,m in result.items():
                np.testing.assert_allclose(m.vertices,self.body.parts[name].vertices+[2,3,4],
                                           atol=1e-14)

    def test_limb_isolation_and_smooth_joint(self):
        for side in ("r","l"):
            name = "arm_"+side
            w = part_weights(self.rig,name,self.body.parts[name].vertices)
            active = {self.rig.names[i] for i in np.flatnonzero(w.max(axis=0))}
            self.assertEqual(active,{"shoulder_"+side,"elbow_"+side})
            y = self.rig.pivots[self.rig.names.index("elbow_"+side),1]
            w_mid = part_weights(self.rig,name,[[0,y,0]])
            np.testing.assert_allclose(sorted(w_mid[0])[-2:],[.5,.5],atol=1e-14)

    def test_dual_quaternion_twist_radius(self):
        theta = np.arange(64)*2*np.pi/64
        ring = np.column_stack((.1*np.cos(theta),np.zeros(64),.1*np.sin(theta)))
        w = np.full((64,2),.5)
        transforms = (np.array([axis_angle([0,1,0],0),axis_angle([0,1,0],np.pi/2)]),
                      np.zeros((2,3)))
        linear = skin(ring,w,transforms,method="linear")
        dual = skin(ring,w,transforms)
        np.testing.assert_allclose(np.linalg.norm(linear,axis=1),.1/np.sqrt(2),atol=1e-14)
        np.testing.assert_allclose(np.linalg.norm(dual,axis=1),.1,atol=1e-14)

    def test_quaternion_sign_and_rigid_translation(self):
        q = axis_angle([1,0,0],.7)
        v = np.array([[.2,.4,.8],[1,2,3]])
        w = np.full((2,2),.5)
        t = np.array([[1.,2,3],[1,2,3]])
        a = skin(v,w,(np.array([q,q]),t))
        b = skin(v,w,(np.array([q,-q]),t))
        expected = skin(v,w,(np.array([q,q]),t),method="linear")
        np.testing.assert_allclose(a,b,atol=1e-14)
        np.testing.assert_allclose(a,expected,atol=1e-14)

    def test_independent_pose_and_clothing_correspondence(self):
        before = self.body.parts["arm_r"].vertices.copy()
        bent = pose_transforms(self.rig,{"elbow_r":axis_angle([1,0,0],-1.2)})
        a = deform_body(self.body,self.rig,bent)
        b = deform_body(self.body,self.rig,pose_transforms(self.rig))
        self.assertGreater(np.max(np.abs(a["arm_r"].vertices-before)),.01)
        np.testing.assert_allclose(a["arm_l"].vertices,b["arm_l"].vertices,atol=1e-14)
        np.testing.assert_array_equal(self.body.parts["arm_r"].vertices,before)
        # Matched outer garment samples at the same height use identical weights.
        outer = before + [.008,0,0]
        np.testing.assert_array_equal(part_weights(self.rig,"arm_r",before),
                                      part_weights(self.rig,"arm_r",outer))
        a["arm_r"].vertices[0] = 99
        self.assertNotEqual(b["arm_r"].vertices[0,0],99)

    def test_rejections(self):
        with self.assertRaises(ValueError):
            pose_transforms(self.rig,{"missing":[1,0,0,0]})
        with self.assertRaises(ValueError):
            pose_transforms(self.rig,{"head":[2,0,0,0]})
        with self.assertRaises(ValueError):
            axis_angle([0,0,0],1)
        with self.assertRaises(ValueError):
            part_weights(self.rig,"missing",[[0,0,0]])
        with self.assertRaises(ValueError):
            skin([[0,0,0]],[[.4]],(np.array([[1,0,0,0]]),np.zeros((1,3))))


if __name__ == "__main__":
    unittest.main()
