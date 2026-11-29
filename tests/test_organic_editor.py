"""Headless editor regression; UI window needs a desktop."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from adaptivecad.organic_editor import (
    Editor,
    EditorState,
    decode_state,
    encode_state,
    export_character,
    preview,
)


class OrganicEditorTests(unittest.TestCase):
    def test_recipe_round_trip_and_rejection(self):
        state=EditorState(angles={"head":25.,"elbow_r":-40.})
        self.assertEqual(decode_state(encode_state(state)),state)
        for bad in ("{}", "[]", encode_state(state).replace('"version": 1','"version": 2'),
                    encode_state(state).replace('"head": 25.0','"head": 999'),
                    " "*16385):
            with self.assertRaises(ValueError):
                decode_state(bad)

    def test_pose_cache_and_independence(self):
        editor=Editor()
        state=EditorState()
        a,rest,maps=editor.evaluate(state)
        b,posed,maps2=editor.evaluate(replace(state,angles={"elbow_r":-60.}))
        self.assertIs(a,b)
        self.assertIs(maps,maps2)
        self.assertGreater(np.max(np.abs(rest["arm_r"]-posed["arm_r"])),.01)
        np.testing.assert_allclose(rest["arm_r"],a.parts["arm_r"].mesh.vertices,atol=1e-14)
        c,_,_=editor.evaluate(replace(state,recipe=replace(state.recipe,height=1.9)))
        self.assertIsNot(a,c)

    def test_preview_views(self):
        c,pts,maps=Editor().evaluate(EditorState())
        front=np.asarray(preview(c,pts,maps,size=(180,240)))
        side=np.asarray(preview(c,pts,maps,yaw=90,size=(180,240)))
        head=np.asarray(preview(c,pts,maps,head_only=True,size=(180,240)))
        self.assertEqual(front.shape,(240,180,3))
        self.assertGreater(np.count_nonzero(np.any(front!=[27,33,42],axis=2)),1000)
        self.assertFalse(np.array_equal(front,side))
        self.assertFalse(np.array_equal(front,head))
        np.testing.assert_array_equal(front,np.asarray(preview(c,pts,maps,size=(180,240))))

    def test_export_recipe_geometry_and_refs(self):
        editor=Editor()
        state=EditorState(surface="fabric",angles={"head":10.})
        c,pts,_=editor.evaluate(state)
        with tempfile.TemporaryDirectory() as temp:
            dest=Path(temp)/"output"
            export_character(dest,state,editor)
            self.assertEqual(decode_state((dest/"recipe.json").read_text()),state)
            lines=(dest/"character.obj").read_text().splitlines()
            vertices=np.array([[float(x) for x in line[2:].split()] for line in lines
                               if line.startswith("v ")])
            np.testing.assert_array_equal(vertices,np.concatenate(list(pts.values())))
            faces=[line[2:].split() for line in lines if line.startswith("f ")]
            self.assertEqual(len(faces),sum(len(p.mesh.faces) for p in c.parts.values()))
            for face in faces:
                for pair in face:
                    v,t=map(int,pair.split("/"))
                    self.assertEqual(v,t)
                    self.assertTrue(1<=v<=len(vertices))
            for name in ("skin","camouflage","boot"):
                self.assertTrue((dest/(name+".png")).is_file())
            with self.assertRaises(FileExistsError):
                export_character(dest,state,editor)


if __name__=="__main__":
    unittest.main()
