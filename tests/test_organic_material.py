"""Focused material map, painting and repeatability tests."""
import unittest

import numpy as np

from adaptivecad.organic_material import (
    MaterialMaps,
    MaterialRecipe,
    generate_material,
    metallic_roughness_rgb,
    normal_from_height,
    paint,
)


class OrganicMaterialTests(unittest.TestCase):
    def test_presets_shapes_and_ranges(self):
        for kind in ("skin","fabric","camouflage","painted_metal"):
            m = generate_material(MaterialRecipe(kind=kind,size=64,wear=.6))
            for a in (m.base_color,m.normal):
                self.assertEqual(a.shape,(64,64,3))
                self.assertEqual(a.dtype,np.uint8)
            for a in (m.roughness,m.metallic):
                self.assertEqual(a.shape,(64,64))
                self.assertEqual(a.dtype,np.uint8)
            self.assertTrue(np.all((m.height>=0)&(m.height<=1)))
            self.assertGreater(np.std(m.base_color.astype(float),axis=(0,1)).max(),1)
            n = m.normal.astype(float)/127.5-1
            np.testing.assert_allclose(np.linalg.norm(n,axis=2),1,atol=.007)

    def test_deterministic_seed_and_change(self):
        a = generate_material(MaterialRecipe(kind="camouflage",size=128,seed=17))
        b = generate_material(MaterialRecipe(kind="camouflage",size=128,seed=17))
        c = generate_material(MaterialRecipe(kind="camouflage",size=128,seed=18))
        for field in ("base_color","roughness","metallic","height","normal"):
            self.assertEqual(getattr(a,field).tobytes(),getattr(b,field).tobytes())
        self.assertFalse(np.array_equal(a.base_color,c.base_color))

    def test_flat_and_wrapped_normal(self):
        h = np.full((16,16),.5)
        np.testing.assert_array_equal(normal_from_height(h),
                                      np.broadcast_to([128,128,255],(16,16,3)))
        h[:,0] = .9
        a = normal_from_height(h)
        self.assertLess(a[8,-1,0],128)
        self.assertGreater(a[8,1,0],128)
        np.testing.assert_array_equal(normal_from_height(h,strength=0),
                                      np.broadcast_to([128,128,255],(16,16,3)))

    def test_painted_metal_exposure_and_packing(self):
        a = generate_material(MaterialRecipe(kind="painted_metal",size=128,wear=0))
        b = generate_material(MaterialRecipe(kind="painted_metal",size=128,wear=1))
        self.assertEqual(np.count_nonzero(a.metallic),0)
        self.assertGreater(np.count_nonzero(b.metallic),0)
        self.assertTrue(np.all(np.isin(b.metallic,[0,255])))
        packed = metallic_roughness_rgb(b)
        np.testing.assert_array_equal(packed[:,:,1],b.roughness)
        np.testing.assert_array_equal(packed[:,:,2],b.metallic)
        self.assertTrue(np.all(packed[:,:,0]==255))

    def test_wrap_paint_locality_and_independence(self):
        a = generate_material(MaterialRecipe(size=64))
        before = a.base_color.copy()
        b = paint(a,uv=(0,.5),radius=.12,color=(1,0,0),roughness=.1,metallic=.5)
        changed = np.any(b.base_color!=before,axis=2)
        self.assertTrue(changed[31,0])
        self.assertTrue(changed[31,-1])
        self.assertFalse(changed[:,16:48].any())
        np.testing.assert_array_equal(a.base_color,before)
        np.testing.assert_array_equal(b.height,a.height)
        np.testing.assert_array_equal(b.normal,a.normal)
        self.assertLess(b.roughness[31,0],a.roughness[31,0])
        self.assertGreater(b.metallic[31,0],0)
        b.height[0,0] = 99
        self.assertNotEqual(a.height[0,0],99)

    def test_linear_light_blending(self):
        h = np.zeros((3,3))
        zero = np.zeros((3,3),dtype=np.uint8)
        a = MaterialMaps(np.zeros((3,3,3),dtype=np.uint8),zero,zero,h,
                         normal_from_height(h))
        b = paint(a,uv=(.5,.5),radius=.1,color=(1,1,1),opacity=.5)
        np.testing.assert_array_equal(b.base_color[1,1],[188,188,188])
        np.testing.assert_array_equal(b.base_color[0,0],[0,0,0])

    def test_zero_opacity(self):
        a = generate_material(MaterialRecipe(size=64))
        b = paint(a,uv=(.5,.5),radius=.2,color=(1,1,1),opacity=0,roughness=0)
        for field in ("base_color","roughness","metallic","height","normal"):
            np.testing.assert_array_equal(getattr(a,field),getattr(b,field))
            self.assertFalse(np.shares_memory(getattr(a,field),getattr(b,field)))

    def test_invalid_inputs(self):
        for kwargs in ({"kind":"unknown"},{"size":65},{"seed":-1},{"wear":2},{"relief":float("nan")}):
            with self.assertRaises(ValueError):
                generate_material(MaterialRecipe(**kwargs))
        with self.assertRaises(ValueError):
            normal_from_height([[0,2],[0,0]])
        a = generate_material(MaterialRecipe(size=64))
        with self.assertRaises(ValueError):
            paint(a,uv=(.5,.5),radius=0,color=(1,1,1))
        with self.assertRaises(ValueError):
            paint(a,uv=(.5,.5),radius=.1,color=(1,1,1),metallic=2)


if __name__ == "__main__":
    unittest.main()
