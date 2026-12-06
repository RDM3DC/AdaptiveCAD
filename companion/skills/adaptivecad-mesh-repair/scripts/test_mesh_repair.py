import unittest,struct
import trimesh
from mesh_repair import repair
class Tests(unittest.TestCase):
 def setUp(self):self.raw=trimesh.creation.box().export(file_type='stl')
 def pack(self,rows):return self.raw[:80]+struct.pack('<I',len(rows))+b''.join(rows)
 def rows(self):return [self.raw[i:i+50] for i in range(84,len(self.raw),50)]
 def test_clean(self):self.assertEqual(repair(self.raw)[1]['output_triangles'],12)
 def test_duplicate(self):r=self.rows();self.assertEqual(repair(self.pack(r+r[:1]))[1]['duplicates_removed'],1)
 def test_open(self):self.assertRaises(ValueError,repair,self.pack(self.rows()[1:]))
 def test_bad_length(self):self.assertRaises(ValueError,repair,self.raw[:-1])
 def test_degenerate(self):r=self.rows();self.assertEqual(repair(self.pack(r+[bytes(50)]))[1]['zero_area_removed'],1)
 def test_flip(self):r=self.rows();x=r[0];r[0]=x[:24]+x[36:48]+x[24:36]+x[48:];self.assertEqual(repair(self.pack(r))[1]['winding_flips'],1)
 def test_idempotent(self):a,_=repair(self.raw);self.assertEqual(repair(a)[0],a)
 def test_two_shells(self):m=trimesh.creation.box();b=m.copy();b.apply_translation([3,0,0]);self.assertRaises(ValueError,repair,trimesh.util.concatenate([m,b]).export(file_type='stl'))
if __name__=='__main__':unittest.main()
