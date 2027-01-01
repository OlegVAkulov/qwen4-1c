"""No model, network or third-party code execution beyond NumPy."""

import tempfile
from pathlib import Path
import unittest

try:
    import numpy as np
    from tools.prepare_sweetand import convert
except ModuleNotFoundError as exc:
    if exc.name != "numpy":
        raise
    raise unittest.SkipTest("PLE conversion requires NumPy") from exc


class PLEConversion(unittest.TestCase):
    def test_known_values(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder) / "in", Path(folder) / "out"
            row = bytes([0, 0x38, 0xB8, 0x40, 0xC0, 0x30, 0xB0, 1] * 4)
            src.write_bytes(row + bytes(32))
            with src.open("rb") as f, dst.open("wb") as d:
                convert(f, d, 0.5)
            a = np.fromfile(dst, dtype="u1").reshape(2, 34)
            decoded = a[:, :2].copy().view("<f2").astype("f4") * a[:, 2:].view("i1")
            expected = np.array([0, 0.5, -0.5, 1, -1, 0.25, -0.25, 1 / 1024] * 4)
            np.testing.assert_allclose(decoded[0], expected, atol=0.0041)
            self.assertFalse(decoded[1].any())

    def test_non_finite(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder) / "in", Path(folder) / "out"
            src.write_bytes(bytes([127] * 32))
            with src.open("rb") as f, dst.open("wb") as d:
                with self.assertRaises(ValueError):
                    convert(f, d, 1.0)
