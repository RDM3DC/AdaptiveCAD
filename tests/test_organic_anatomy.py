"""Focused mannequin, sculpting and garment-envelope regression."""
import unittest

import numpy as np

from adaptivecad.organic_anatomy import fitted_layer, mannequin, sculpt
from adaptivecad.organic_mesh import mesh_report, profile_loft

SECTIONS = [[0, .1, .02, .08, .06, 2], [.3, .12, .01, .11, .08, 2.5],
            [.6, .1, 0, .06, .05, 2]]


class OrganicAnatomyTests(unittest.TestCase):
    def closed(self, mesh):
        r = mesh_report(mesh)
        for k in ("boundary_edges", "nonmanifold_edges", "orientation_errors",
                  "degenerate_faces"):
            self.assertEqual(r[k], 0)
        self.assertGreater(r["signed_volume"], 0)

    def test_body_all_parts_closed(self):
        body = mannequin()
        self.assertEqual(len(body.parts), 12)
        self.assertEqual(len(body.landmarks), 16)
        for mesh in body.parts.values():
            self.closed(mesh)
        points = np.concatenate([m.vertices for m in body.parts.values()])
        self.assertAlmostEqual(points[:, 1].min(), 0)
        self.assertAlmostEqual(points[:, 1].max(), 1.78)

    def test_height_and_build(self):
        a = mannequin(height=1.78, build=1)
        b = mannequin(height=2, build=1.2)
        for name in a.parts:
            factor = np.array([2/1.78*1.2, 2/1.78, 2/1.78*1.2])
            np.testing.assert_allclose(b.parts[name].vertices,
                                       a.parts[name].vertices * factor, atol=1e-13)
        self.assertAlmostEqual(b.landmarks["head"][1], 1.60*2/1.78)

    def test_mirrored_limbs_and_landmarks(self):
        body = mannequin()
        for part in ("arm", "leg", "hand", "foot"):
            r, l = body.parts[part+"_r"], body.parts[part+"_l"]
            np.testing.assert_array_equal(l.vertices, r.vertices * [-1, 1, 1])
        for joint in ("hip", "knee", "ankle", "shoulder", "elbow", "wrist"):
            np.testing.assert_allclose(body.landmarks[joint+"_l"],
                                       np.array(body.landmarks[joint+"_r"])*[-1,1,1])

    def test_sculpt_locality_and_independent_edit(self):
        a = profile_loft(SECTIONS)
        before = a.vertices.copy()
        center = before[20].copy()
        radius = .06
        delta = np.array([.005, 0, 0])
        b = sculpt(a, center, radius, delta)
        outside = np.linalg.norm(before-center, axis=1) >= radius
        np.testing.assert_array_equal(b.vertices[outside], before[outside])
        np.testing.assert_allclose(b.vertices[20], center + delta)
        np.testing.assert_array_equal(a.vertices, before)
        np.testing.assert_array_equal(b.faces, a.faces)
        self.closed(b)

    def test_fitting_radial_clearance_all_lods(self):
        for sides, steps in ((16,4),(32,8),(64,16)):
            inner, outer = fitted_layer(SECTIONS, radial_clearance=.012,
                                         sides=sides, steps=steps)
            self.closed(inner)
            self.closed(outer)
            np.testing.assert_array_equal(inner.faces, outer.faces)
            delta = outer.vertices - inner.vertices
            np.testing.assert_allclose(np.linalg.norm(delta[:-2], axis=1), .012,
                                       atol=1e-14)
            np.testing.assert_array_equal(delta[:,1], 0)
            np.testing.assert_array_equal(delta[-2:], 0)
            self.assertGreater(mesh_report(outer)["signed_volume"],
                               mesh_report(inner)["signed_volume"])

    def test_invalid_settings(self):
        for kwargs in ({"height": 0}, {"build": 2}, {"height": float("nan")}):
            with self.assertRaises(ValueError):
                mannequin(**kwargs)
        mesh = profile_loft(SECTIONS)
        with self.assertRaises(ValueError):
            sculpt(mesh, [0,0,0], .01, [.1,0,0])
        for kwargs in ({"radial_clearance": 0}, {"sides": 17}):
            with self.assertRaises(ValueError):
                fitted_layer(SECTIONS, **kwargs)


if __name__ == "__main__":
    unittest.main()
