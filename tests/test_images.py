"""Unit: pictures are opened safely, and none that could be a chart is thrown away."""

import os
import tempfile
import unittest
from unittest import mock

from PIL import Image

from email_charts import images
from tests.support import picture, png


class Opening(unittest.TestCase):
    def label(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x")
            if data is not None:
                with open(p, "wb") as fh:
                    fh.write(data)
            with self.assertRaises(images.ImageProblem) as e:
                images.open_rgb(p)
            return e.exception.label

    def test_problems_are_told_apart(self):
        good = png(picture())
        self.assertEqual(self.label(None), "unavailable")
        self.assertEqual(self.label(b"<svg/>"), "unsupported")
        self.assertEqual(self.label(good[: len(good) // 2]), "unreadable")
        with mock.patch.object(images, "MAX_PIXELS", 100):
            self.assertEqual(self.label(good), "excluded")
        with mock.patch.object(images, "open", side_effect=PermissionError(13, "x"), create=True):
            self.assertEqual(self.label(good), "unavailable")
        with mock.patch("PIL.Image.open", side_effect=Image.DecompressionBombError):
            self.assertEqual(self.label(good), "excluded")

    def test_transparent_becomes_white(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.png")
            Image.new("RGBA", (200, 200), (0, 0, 0, 0)).save(p)
            self.assertEqual(images.open_rgb(p).getpixel((5, 5)), (255, 255, 255))


class Shapes(unittest.TestCase):
    def test_wide_strips_are_kept_and_spacers_are_not(self):
        for size in ((2400, 140), (140, 2400), (800, 500), (600, 60)):
            self.assertFalse(images.too_small(size), size)
        for size in ((1, 1), (2000, 10), (100, 100), (300, 39)):
            self.assertTrue(images.too_small(size), size)

    def test_tiles(self):
        self.assertEqual([max(x.size) for x in images.views(picture())], [800] + [1560] * 4)
        self.assertEqual([max(x.size) for x in images.views(picture(1, (2000, 1000)))], [1560] * 10)
        strip = images.views(picture(1, (2400, 140)))
        self.assertEqual(images.grid((2400, 140)), (9, 1))
        self.assertTrue(all(x.height > 140 for x in strip[1:]))  # enlarged, not squeezed
        self.assertEqual(images.grid((140, 2400)), (1, 9))

    def test_one_changed_digit_is_a_new_picture(self):
        a, b = (picture(1, text=t) for t in ("5,731.50", "5,731.80"))
        self.assertNotEqual(images.fingerprint(a), images.fingerprint(b))


if __name__ == "__main__":
    unittest.main()
