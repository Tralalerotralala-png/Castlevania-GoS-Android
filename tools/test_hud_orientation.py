import unittest
from hud_orientation import AffineY, texture_y, clip_position, infer_affine, correction

class OrientationTests(unittest.TestCase):
    def test_uv_flip(self):
        self.assertEqual(texture_y(.25, True), .75)
    def test_uv_identity(self):
        self.assertEqual(texture_y(.25), .25)
    def test_double_flip_cancels(self):
        f=AffineY(-1,1)
        self.assertEqual(f.then(f),AffineY())
    def test_clip_w_unchanged(self):
        self.assertEqual(clip_position(1,2,3,4,flip_y=True),(1,-2,3,4))
    def test_clip_depth_only(self):
        self.assertEqual(clip_position(1,2,0,4,zero_to_one_depth=True),(1,2,-4,4))
        self.assertEqual(clip_position(1,2,4,4,zero_to_one_depth=True),(1,2,4,4))
    def test_no_assumed_depth_conversion(self):
        self.assertEqual(clip_position(1,2,-3,4),(1,2,-3,4))
    def test_fit_identity(self):
        self.assertEqual(infer_affine(0,1,0,1),AffineY())
    def test_fit_flip(self):
        self.assertEqual(infer_affine(0,1,1,0),AffineY(-1,1))
    def test_placement_not_flip(self):
        self.assertEqual(correction(AffineY(1,20),AffineY()),AffineY(1,-20))
    def test_scale_and_offset(self):
        self.assertAlmostEqual(correction(AffineY(2,5),AffineY())(9),2)
    def test_zero_scale_rejected(self):
        with self.assertRaises(ValueError): correction(AffineY(0,3),AffineY())
    def test_degenerate_fit_rejected(self):
        with self.assertRaises(ValueError): infer_affine(1,1,0,1)

if __name__=='__main__': unittest.main()
