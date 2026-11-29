"""Numerical checks for analytic leg IK and planted contact targets."""
import unittest

import numpy as np

from adaptivecad.organic_character import CharacterRecipe, build_character
from adaptivecad.organic_grounding import ankle_errors, grounded_gait, solve_leg
from adaptivecad.organic_skinning import _rotate, pose_transforms, skin


class OrganicGroundingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.character=build_character(lod="far")
        cls.rig=cls.character.skeleton

    def test_analytic_targets_and_bone_lengths(self):
        rig=self.rig
        for side in ("r","l"):
            i,j,k=[rig.names.index(n+"_"+side) for n in ("hip","knee","ankle")]
            root=np.array([.04,-.10,.13])
            target=rig.pivots[k]+[.02,.03,.18]
            result=solve_leg(rig,side,target,root_translation=root)
            q,t=pose_transforms(rig,result.rotations,root)
            hip,knee,ankle=[_rotate(q[x],rig.pivots[x])+t[x] for x in (i,j,k)]
            np.testing.assert_allclose(ankle,target,atol=1e-12)
            np.testing.assert_allclose(knee,result.knee,atol=1e-12)
            self.assertAlmostEqual(np.linalg.norm(knee-hip),
                                   np.linalg.norm(rig.pivots[j]-rig.pivots[i]),places=12)
            self.assertAlmostEqual(np.linalg.norm(ankle-knee),
                                   np.linalg.norm(rig.pivots[k]-rig.pivots[j]),places=12)
            np.testing.assert_allclose(abs(q[k][0]),1,atol=1e-12)
            np.testing.assert_allclose(q[k][1:],0,atol=1e-12)

    def test_unreachable_and_degenerate_rejected(self):
        with self.assertRaises(ValueError):
            solve_leg(self.rig,"r",[0,-10,0])
        with self.assertRaises(ValueError):
            solve_leg(self.rig,"r",[0,.3,0],pole=[0,0,0])
        with self.assertRaises(ValueError):
            grounded_gait(self.rig,0,ground=(0,.5))
        with self.assertRaises(ValueError):
            grounded_gait(self.rig,-.01)

    def test_stance_contact_and_swing_clearance(self):
        c=self.character
        for kind in ("walk","run"):
            for ground in ((0.,0.),(.045,-.025)):
                previous={}
                swing_height=0.
                for phase in np.linspace(0,2,241):
                    sample=grounded_gait(c.skeleton,phase,kind=kind,ground=ground)
                    self.assertLess(max(ankle_errors(c.skeleton,sample).values()),1e-10)
                    transforms=pose_transforms(c.skeleton,sample.rotations,sample.root_translation)
                    for side,height in zip(("r","l"),ground):
                        part=c.parts["foot_"+side]
                        for method in ("linear","dual_quaternion"):
                            vertices=skin(part.mesh.vertices,part.weights,transforms,method=method)
                            floor=float(vertices[:,1].min())
                            self.assertGreaterEqual(floor,height-1e-10)
                            if sample.stance[side]:
                                self.assertAlmostEqual(floor,height,places=10)
                                if side in previous:
                                    np.testing.assert_allclose(vertices,previous[side],atol=1e-10)
                            else:
                                swing_height=max(swing_height,floor-height)
                        if sample.stance[side]:
                            previous[side]=vertices
                        else:
                            previous.pop(side,None)
                self.assertGreater(swing_height,.05)

    def test_periodic_relative_motion(self):
        for kind in ("walk","run"):
            a=grounded_gait(self.rig,.23,kind=kind)
            b=grounded_gait(self.rig,1.23,kind=kind)
            delta=b.root_translation-a.root_translation
            self.assertGreater(delta[2],0)
            for side in ("r","l"):
                np.testing.assert_allclose(b.targets[side]-a.targets[side],delta,atol=1e-12)
            for name in a.rotations:
                np.testing.assert_allclose(a.rotations[name],b.rotations[name],atol=1e-12)

    def test_body_sizes(self):
        for height,build in ((1.2,.75),(2.3,1.35)):
            rig=build_character(CharacterRecipe(height=height,build=build),lod="far").skeleton
            for kind in ("walk","run"):
                for phase in np.linspace(0,1,33):
                    s=grounded_gait(rig,phase,kind=kind)
                    self.assertLess(max(ankle_errors(rig,s).values()),1e-10)

    def test_contact_transition_continuity(self):
        for kind,duty in (("walk",.6),("run",.45)):
            for boundary in (duty,1.):
                a=grounded_gait(self.rig,boundary-1e-6,kind=kind)
                b=grounded_gait(self.rig,boundary+1e-6,kind=kind)
                np.testing.assert_allclose(a.targets["r"],b.targets["r"],atol=1e-10,rtol=0)


if __name__=="__main__":
    unittest.main()
