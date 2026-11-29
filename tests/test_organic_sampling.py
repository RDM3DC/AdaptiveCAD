"""Regression for sampled adaptive lofts and UV vertex correspondence."""
import unittest

import numpy as np

from adaptivecad.organic_mesh import Mesh, mesh_report, profile_loft
from adaptivecad.organic_sampling import adaptive_loft, loft_uv

SECTIONS = [[0,0,0,.08,.06,2], [.2,0,0,.08,.06,2],
            [.5,.03,.01,.15,.09,3], [.8,.03,.01,.15,.09,3]]


class OrganicSamplingTests(unittest.TestCase):
    def test_straight_sections_require_only_endpoints(self):
        sections = [[0,0,0,.1,.1,2],[1,0,0,.1,.1,2]]
        a = adaptive_loft(sections,tolerance=.0001,sides=32)
        np.testing.assert_array_equal(a.stations,[0,1])
        self.assertEqual(len(a.mesh.faces),128)
        self.assertLess(a.estimated_error,1e-12)

    def test_adaptive_refinement_and_original_sections(self):
        coarse = adaptive_loft(SECTIONS,tolerance=.005,sides=32)
        fine = adaptive_loft(SECTIONS,tolerance=.0005,sides=32)
        self.assertGreater(len(fine.stations),len(coarse.stations))
        self.assertLessEqual(fine.estimated_error,.0005)
        for y in (0,.2,.5,.8):
            self.assertTrue(np.any(np.isclose(fine.stations,y,atol=1e-14,rtol=0)))
        for a in (coarse,fine):
            r = mesh_report(a.mesh)
            for key in ("boundary_edges","orientation_errors","nonmanifold_edges","degenerate_faces"):
                self.assertEqual(r[key],0,key)
            self.assertGreater(r["signed_volume"],0)

    def test_dense_axial_reference(self):
        # Independent uniform reference samples; this is a finite sampled
        # comparison, not a proof of a global approximation bound.
        sides=32
        a=adaptive_loft(SECTIONS,tolerance=.001,sides=sides)
        reference=profile_loft(SECTIONS,sides=sides,steps=64)
        ref=reference.vertices[:-2].reshape(-1,sides,3)
        rings=a.mesh.vertices[:-2].reshape(-1,sides,3)
        y=ref[:,0,1]
        i=np.clip(np.searchsorted(a.stations,y,side="right")-1,0,len(rings)-2)
        t=(y-a.stations[i])/(a.stations[i+1]-a.stations[i])
        reconstructed=rings[i]+(rings[i+1]-rings[i])*t[:,None,None]
        self.assertLess(np.linalg.norm(reconstructed-ref,axis=2).max(),.0013)

    def test_depth_limit_refuses_unmet_tolerance(self):
        with self.assertRaises(ValueError):
            adaptive_loft(SECTIONS,tolerance=.000001,max_depth=0)

    def test_uv_seams_preserve_original_faces(self):
        sides=32
        a=adaptive_loft(SECTIONS,sides=sides)
        uv=loft_uv(a.mesh,sides)
        np.testing.assert_array_equal(uv.vertices,a.mesh.vertices[uv.source_indices])
        np.testing.assert_array_equal(uv.source_indices[uv.faces],a.mesh.faces)
        self.assertTrue(np.all((uv.uv>=0)&(uv.uv<=1)))
        for i in range(len(a.stations)):
            left=i*(sides+1)
            right=left+sides
            np.testing.assert_array_equal(uv.vertices[left],uv.vertices[right])
            self.assertEqual(uv.uv[left,0],0)
            self.assertEqual(uv.uv[right,0],1)
            self.assertEqual(uv.uv[left,1],uv.uv[right,1])

    def test_cap_islands_and_nondegenerate_uv(self):
        sides=32
        m=profile_loft(SECTIONS,sides=sides,steps=8)
        u=loft_uv(m,sides)
        tri=u.uv[u.faces]
        a,b=tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]
        self.assertTrue(np.all(np.abs(a[:,0]*b[:,1]-a[:,1]*b[:,0])>1e-12))
        bottom=u.uv[u.faces[-2*sides:-sides]]
        top=u.uv[u.faces[-sides:]]
        self.assertTrue(np.all(bottom[...,0]<.5))
        self.assertTrue(np.all(top[...,0]>.5))
        self.assertTrue(np.all(bottom[...,1]<.5))
        self.assertTrue(np.all(top[...,1]<.5))

    def test_invalid_inputs(self):
        m=profile_loft(SECTIONS,sides=32)
        with self.assertRaises(ValueError):
            loft_uv(Mesh(m.vertices,m.faces[:,::-1]),32)
        with self.assertRaises(ValueError):
            loft_uv(m,31)
        with self.assertRaises(ValueError):
            adaptive_loft(SECTIONS,tolerance=0)


if __name__=="__main__":
    unittest.main()
