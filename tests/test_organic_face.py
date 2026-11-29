"""Focused regression for parametric head geometry and face morphs."""
import unittest

import numpy as np

from adaptivecad.organic_face import FaceParameters, make_face, morph_delta
from adaptivecad.organic_mesh import Mesh, mesh_report


class OrganicFaceTests(unittest.TestCase):
    def assert_closed(self, mesh):
        r = mesh_report(mesh)
        for key in ("boundary_edges", "nonmanifold_edges", "orientation_errors",
                    "degenerate_faces"):
            self.assertEqual(r[key], 0, key)
        self.assertGreater(r["signed_volume"], 0)

    def test_closed_parts_and_dimensions(self):
        for sides, steps in ((32, 4), (64, 8), (128, 16)):
            face = make_face(sides=sides, steps=steps)
            self.assertEqual(set(face.parts), {"head", "eye_r", "eye_l", "ear_r", "ear_l"})
            for mesh in face.parts.values():
                self.assert_closed(mesh)
            head = face.parts["head"].vertices
            self.assertEqual(head[:, 1].min(), 0)
            self.assertEqual(head[:, 1].max(), .25)

    def test_symmetry(self):
        sides, steps = 64, 8
        face = make_face(FaceParameters(jaw=.6, nose=.8, smile=.7),
                         sides=sides, steps=steps)
        head = face.parts["head"].vertices[:-2].reshape(-1, sides, 3)
        indices = (sides//2 - np.arange(sides)) % sides
        np.testing.assert_allclose(head[:, indices], head*[-1, 1, 1], atol=1e-13)
        for part in ("eye", "ear"):
            np.testing.assert_array_equal(face.parts[part+"_l"].vertices,
                                          face.parts[part+"_r"].vertices*[-1,1,1])

    def test_individual_controls(self):
        base = make_face(sides=64, steps=8)
        for name in ("jaw", "cheek", "nose", "lips", "brow", "smile", "ears"):
            changed = make_face(FaceParameters(**{name: .8}), sides=64, steps=8)
            part = "ear_r" if name == "ears" else "head"
            self.assertGreater(np.max(np.abs(changed.parts[part].vertices
                                             - base.parts[part].vertices)), 1e-4, name)
            for key in base.parts:
                np.testing.assert_array_equal(base.parts[key].faces, changed.parts[key].faces)
                self.assert_closed(changed.parts[key])

    def test_morph_and_independent_arrays(self):
        a = make_face(sides=64, steps=8).parts["head"]
        b = make_face(FaceParameters(smile=1, nose=.5), sides=64, steps=8).parts["head"]
        delta = morph_delta(a, b)
        np.testing.assert_allclose(a.vertices + delta, b.vertices, atol=1e-15)
        self.assertGreater(np.linalg.norm(delta), 0)
        old = a.vertices.copy()
        delta[0] = 99
        np.testing.assert_array_equal(a.vertices, old)
        with self.assertRaises(ValueError):
            morph_delta(a, Mesh(b.vertices, b.faces[:, ::-1]))

    def test_expression_preserves_rear_and_caps(self):
        sides, steps = 64, 8
        a = make_face(sides=sides, steps=steps).parts["head"].vertices
        b = make_face(FaceParameters(smile=1, lips=1), sides=sides, steps=steps).parts["head"].vertices
        # Angles on rear half of each ring.
        rear = np.sin(np.arange(sides)*2*np.pi/sides) < -.01
        np.testing.assert_allclose(a[:-2].reshape(-1,sides,3)[:,rear],
                                   b[:-2].reshape(-1,sides,3)[:,rear], atol=1e-15)
        np.testing.assert_array_equal(a[:sides], b[:sides])
        np.testing.assert_array_equal(a[-(sides+2):], b[-(sides+2):])

    def test_extreme_combinations(self):
        for sign in (-1, 1):
            for mesh in make_face(FaceParameters(*([sign]*7)),
                                  sides=64, steps=8).parts.values():
                self.assert_closed(mesh)

    def test_repeatable_and_validation(self):
        a = make_face(sides=32, steps=4)
        b = make_face(sides=32, steps=4)
        for name in a.parts:
            self.assertEqual(a.parts[name].vertices.tobytes(), b.parts[name].vertices.tobytes())
        for args in ({"params": FaceParameters(nose=2)}, {"params": FaceParameters(smile=float("nan"))},
                     {"sides": 33}, {"steps": 0}):
            with self.assertRaises(ValueError):
                make_face(**args)


if __name__ == "__main__":
    unittest.main()
