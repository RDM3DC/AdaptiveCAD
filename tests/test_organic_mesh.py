"""Focused tests for organic mesh tools; no GUI or optional CAD runtime."""
import unittest

import numpy as np

from adaptivecad.organic_mesh import Mesh, mesh_report, mirror, profile_loft


SECTIONS = [
    [0.0, 0.02, 0.0, 0.12, 0.08, 2.0],
    [0.23, 0.0, 0.02, 0.17, 0.10, 2.5],
    [0.50, -0.01, 0.0, 0.08, 0.07, 2.0],
]


class OrganicMeshTests(unittest.TestCase):
    def assert_closed(self, mesh):
        r = mesh_report(mesh)
        for k in ("boundary_edges", "nonmanifold_edges", "orientation_errors",
                  "degenerate_faces"):
            self.assertEqual(r[k], 0, k)
        self.assertGreater(r["signed_volume"], 0)
        return r

    def test_closed_loft_and_counts(self):
        m = profile_loft(SECTIONS, sides=32, steps=12)
        r = self.assert_closed(m)
        self.assertEqual(r["vertices"], 25 * 32 + 2)
        self.assertEqual(r["triangles"], 2 * 25 * 32)

    def test_stations_match_superellipse(self):
        sides, steps = 64, 8
        m = profile_loft(SECTIONS, sides=sides, steps=steps)
        for i, (y, x, z, rx, rz, p) in enumerate(SECTIONS):
            ring = m.vertices[i * steps * sides:i * steps * sides + sides]
            np.testing.assert_allclose(ring[:, 1], y, atol=1e-14)
            norm = abs((ring[:, 0] - x) / rx) ** p + abs((ring[:, 2] - z) / rz) ** p
            np.testing.assert_allclose(norm, 1, atol=1e-13)

    def test_cylinder_volume(self):
        m = profile_loft([[0, 0, 0, .1, .1, 2], [1, 0, 0, .1, .1, 2]],
                         sides=128)
        volume = self.assert_closed(m)["signed_volume"]
        self.assertLess(abs(volume / (np.pi * .01) - 1), .001)

    def test_folds_preserve_caps_and_connectivity(self):
        a = profile_loft(SECTIONS, sides=64, steps=16)
        b = profile_loft(SECTIONS, sides=64, steps=16, fold_amplitude=.08)
        self.assert_closed(b)
        np.testing.assert_array_equal(a.faces, b.faces)
        np.testing.assert_allclose(a.vertices[:64], b.vertices[:64], atol=1e-14)
        np.testing.assert_allclose(a.vertices[-66:], b.vertices[-66:], atol=1e-14)
        self.assertGreater(np.max(np.abs(a.vertices - b.vertices)), .001)

    def test_mirror_volume_and_independent_edit(self):
        a = profile_loft(SECTIONS)
        b = mirror(a, plane=.3)
        self.assertAlmostEqual(self.assert_closed(a)["signed_volume"],
                               self.assert_closed(b)["signed_volume"], places=12)
        np.testing.assert_allclose(b.vertices[:, 0], .6 - a.vertices[:, 0])
        np.testing.assert_allclose(mirror(b, plane=.3).vertices, a.vertices, atol=1e-14)
        b.vertices[0, 0] = 20
        self.assertNotEqual(a.vertices[0, 0], 20)

    def test_repeatable_and_lod(self):
        for sides, steps in ((16, 4), (32, 8), (64, 16)):
            a = profile_loft(SECTIONS, sides=sides, steps=steps)
            b = profile_loft(SECTIONS, sides=sides, steps=steps)
            self.assert_closed(a)
            self.assertEqual(a.vertices.tobytes(), b.vertices.tobytes())
            self.assertEqual(a.faces.tobytes(), b.faces.tobytes())

    def test_diagnostic_negative_controls(self):
        a = profile_loft(SECTIONS)
        self.assertGreater(mesh_report(Mesh(a.vertices, a.faces[1:]))["boundary_edges"], 0)
        f = a.faces.copy()
        f[0] = f[0, ::-1]
        self.assertGreater(mesh_report(Mesh(a.vertices, f))["orientation_errors"], 0)
        self.assertLess(mesh_report(Mesh(a.vertices, a.faces[:, ::-1]))["signed_volume"], 0)

    def test_bad_inputs(self):
        for bad in ([], SECTIONS[::-1], [[0,0,0,0,1,2],[1,0,0,1,1,2]],
                    [[0,0,0,1,1,9],[1,0,0,1,1,2]]):
            with self.assertRaises(ValueError):
                profile_loft(bad)
        for kwargs in ({"sides": 0}, {"steps": 0}, {"fold_amplitude": .3},
                       {"sides": 8, "fold_amplitude": .1}):
            with self.assertRaises(ValueError):
                profile_loft(SECTIONS, **kwargs)
        with self.assertRaises(ValueError):
            profile_loft([[i,0,0,1,1,2] for i in range(256)], sides=256, steps=64)


if __name__ == "__main__":
    unittest.main()
