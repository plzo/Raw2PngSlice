"""Pixel-level regression checks using tiny synthetic volumes only."""
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from raw_to_png import ConversionCancelled, convert, inspect_volume, parse_index_list, scale_to_uint8


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.volume = np.arange(60, dtype=np.uint8).reshape(3, 4, 5)
        self.raw = self.root / "样例[5x4x3].raw"
        self.volume.tofile(self.raw)

    def tearDown(self):
        self.temp.cleanup()

    def export(self, axis="z", **kwargs):
        args = dict(raw_file=self.raw, output_dir=self.root / axis, dims=None,
                    dtype_name=None, axis=axis, index_text=None, start=None,
                    stop=None, step=1, window=None, invert=False)
        args.update(kwargs)
        return convert(**args)

    def pixels(self, path):
        with Image.open(path) as image:
            return np.array(image)

    def test_all_axes_preserve_pixels_and_orientation(self):
        for axis, size in (("z", 3), ("y", 4), ("x", 5)):
            with self.subTest(axis=axis):
                out, count = self.export(axis)
                self.assertEqual(count, size)
                for i in range(size):
                    expected = {"z": lambda: self.volume[i], "y": lambda: self.volume[:, i, :],
                                "x": lambda: self.volume[:, :, i].T}[axis]()
                    np.testing.assert_array_equal(self.pixels(out / f"{axis}_{i:04d}.png"), expected)

    def test_16_bit_endianness_and_manual_window(self):
        values = (self.volume.astype(np.uint16) * 100)
        expected = np.clip(values[1].astype(np.float32) * 255 / 5900, 0, 255).astype(np.uint8)
        for name, dtype in (("uint16le", "<u2"), ("uint16be", ">u2")):
            values.astype(dtype).tofile(self.raw)
            out, count = self.export(dtype_name=name, index_text="1", window=(0, 5900))
            self.assertEqual(count, 1)
            np.testing.assert_array_equal(self.pixels(out / "z_0001.png"), expected)

    def test_range_and_discrete_indexes(self):
        out, count = self.export(start=0, stop=3, step=2)
        self.assertEqual(count, 2)
        self.assertEqual(sorted(p.name for p in out.glob("*.png")), ["z_0000.png", "z_0002.png"])
        self.assertEqual(parse_index_list("2，0,2"), [2, 0])
        self.assertEqual(self.export("y", index_text="2,0,2")[1], 2)

    def test_constant_uint16_and_inversion(self):
        plane = np.full((4, 5), 1234, dtype=np.uint16)
        np.testing.assert_array_equal(scale_to_uint8(plane, None, False), np.zeros((4, 5), np.uint8))
        np.testing.assert_array_equal(scale_to_uint8(plane, None, True), np.full((4, 5), 255, np.uint8))
        out, _ = self.export(index_text="0", invert=True)
        np.testing.assert_array_equal(self.pixels(out / "z_0000.png"), 255 - self.volume[0])

    def test_invalid_inputs_write_nothing(self):
        for bad in (dict(dims=(1, 2, 3)), dict(axis="q"), dict(step=0),
                    dict(index_text="3"), dict(start=2, stop=1), dict(start=0, stop=0),
                    dict(window=(1, 1)), dict(window=(0, float("nan"))), dict(index_text=",")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.export(**bad)
        self.assertFalse((self.root / "z").exists())

    def test_auto_dtype_and_size_validation(self):
        self.assertEqual(inspect_volume(self.raw, None, None)[1], np.dtype("uint8"))
        self.volume.astype("<u2").tofile(self.raw)
        self.assertEqual(inspect_volume(self.raw, None, None)[1], np.dtype("<u2"))

    def test_cancel_retains_completed_slices(self):
        progress = []
        with self.assertRaises(ConversionCancelled) as caught:
            self.export(progress=lambda n, total, path: progress.append(n), should_cancel=lambda: len(progress) >= 1)
        self.assertEqual(caught.exception.count, 1)
        self.assertEqual(len(list((self.root / "z").glob("*.png"))), 1)


if __name__ == "__main__":
    unittest.main()
