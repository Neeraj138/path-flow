import unittest

import numpy as np
from PIL import Image

from pathflow.qc import assess_thumbnail, with_coverage
from pathflow.tiler import axis_starts, mpp


class CoverageTests(unittest.TestCase):
    def test_axes(self):
        for length in (1, 223, 224, 225, 448, 449, 2220, 2967):
            offsets = axis_starts(length, 224)
            self.assertEqual(offsets, sorted(set(offsets)))
            self.assertEqual(offsets[0], 0)
            self.assertEqual(offsets[-1], max(0, length - 224))
            self.assertTrue(all(b-a == 224 for a,b in zip(offsets, offsets[1:-1])))
            self.assertTrue(all(b-a <= 224 for a,b in zip(offsets, offsets[1:])))

    def test_invalid_mpp(self):
        for val in ('nan', 'bad', 'inf', 0, -1, None):
            self.properties = {'x': val}
            self.assertIsNone(mpp(self, 'x'))

    def test_stain_and_folds(self):
        for color, expected in [([220,190,230],'pale_stain'), ([95,40,80],'over_stained'),
                                ([183,106,157],'normal')]:
            arr = np.full((100,100,3),color,dtype=np.uint8)
            arr[::2,::2] += 10
            qc = assess_thumbnail(Image.fromarray(arr))
            self.assertEqual(qc['stain_status'], expected)
            self.assertEqual(qc['status'], 'PASS' if expected=='normal' else 'PASS_WITH_WARNINGS')
        arr[:6] = [72,18,39]
        qc = assess_thumbnail(Image.fromarray(arr))
        self.assertEqual(qc['warnings'], ['folded_tissue'])
        self.assertAlmostEqual(qc['fold_fraction'], .06)
        self.assertEqual(with_coverage(qc,dict(selected_tiles=2,coverage_complete=False))['warnings'],
                         ['folded_tissue','partial_scan'])

    def test_rejection(self):
        for color, reason in [('white','blank'), ((183,106,157),'blurry')]:
            qc = assess_thumbnail(Image.new('RGB',(100,100),color))
            self.assertEqual((qc['status'],qc['reason']),('QC_REJECTED',reason))
